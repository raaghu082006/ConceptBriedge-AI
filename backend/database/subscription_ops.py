"""SQLite persistence & business logic for 15-day trials, subscriptions, and Razorpay billing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import secrets
from typing import Any, Optional

import httpx

from config.settings import Settings, get_settings
from database.db import (
    DatabaseValidationError,
    RecordNotFoundError,
    ensure_database_initialized,
    transaction,
)
from utils.logger import log_event


class SubscriptionAccessError(Exception):
    """Raised when an account's trial or paid subscription has expired or been cancelled."""


class PaymentConfigurationError(Exception):
    """Raised when live payment provider credentials are missing or invalid."""


class PaymentVerificationError(Exception):
    """Raised when payment checkout or webhook signature verification fails."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso(raw: Optional[str]) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _plan_display_name(plan_code: Optional[str], cfg: Settings) -> str:
    labels = {
        "free_trial": f"{cfg.trial_days}-Day Free Trial",
        "student_basic": "Student Basic",
        "student_pro": "Student Pro",
        "demo": "Demo Workspace Sandbox",
    }
    return labels.get(str(plan_code or ""), str(plan_code or "Subscription Plan"))


def canonicalize_email_for_trial(email: Optional[str]) -> str:
    """Normalize email (strip +subaddress and gmail dots) to prevent unlimited repeat trials."""
    clean = str(email or "").strip().lower()
    if "@" not in clean:
        return clean
    local, domain = clean.split("@", 1)
    if "+" in local:
        local = local.split("+", 1)[0]
    if domain in {"gmail.com", "googlemail.com"}:
        local = local.replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def get_configured_plans(settings: Optional[Settings] = None) -> dict[str, Any]:
    """Return backend-configured pricing catalog, trial policy, tax rate, and gateway readiness."""
    cfg = settings or get_settings()
    sandbox_active = bool(cfg.payment_sandbox_mode and cfg.app_env != "production")
    plans = [
        {
            "code": "free_trial",
            "name": f"{cfg.trial_days}-Day Free Trial",
            "priceInr": 0,
            "currency": "INR",
            "billingPeriod": f"{cfg.trial_days} days",
            "trialDays": cfg.trial_days,
            "tagline": "Full platform access to map concepts, upload PDFs/PPTX/images, and study.",
            "features": [
                f"{cfg.trial_days} days of full AI Tutor & Adaptive Explanations",
                "Local PDF, PPT/PPTX & OCR material extraction",
                "3D Knowledge Graph & Spaced Revision Planner",
                "English, Hindi & Kannada workspace support",
            ],
            "popular": False,
        },
        {
            "code": "student_basic",
            "name": "Student Basic",
            "priceInr": int(cfg.basic_plan_price_inr),
            "currency": "INR",
            "billingPeriod": "monthly",
            "trialDays": 0,
            "tagline": "Consistent daily study, quizzes, and multilingual learning guidance.",
            "features": [
                "Unlimited local PDF, PPTX & image uploads",
                "Diagnostic quizzes & deterministic weak-concept analysis",
                "Personalized 7-day Revision Planner & Analytics",
                "Multilingual AI Tutor (English, Hindi, Kannada)",
            ],
            "popular": False,
        },
        {
            "code": "student_pro",
            "name": "Student Pro",
            "priceInr": int(cfg.pro_plan_price_inr),
            "currency": "INR",
            "billingPeriod": "monthly",
            "trialDays": 0,
            "tagline": "Full AI Voice Tutor + Google Cloud speech, exam drills, and unlimited concept mastery.",
            "features": [
                "Everything in Student Basic",
                "Full AI Voice Tutor + en-IN / hi-IN / kn-IN server speech synthesis",
                "Unlimited remedial Practice Zone sessions & deep explanations",
                "Priority concept-gap dependency diagnostics",
            ],
            "popular": True,
        },
    ]
    return {
        "currency": "INR",
        "trialDays": int(cfg.trial_days),
        "taxRatePercent": float(cfg.tax_rate_percent),
        "cancellationPolicy": cfg.subscription_cancellation_policy,
        "provider": "razorpay",
        "razorpayMode": cfg.razorpay_mode,
        "livePaymentsEnabled": cfg.is_razorpay_configured,
        "webhookConfigured": bool(cfg.razorpay_webhook_secret),
        "sandboxMode": sandbox_active,
        "razorpayKeyId": cfg.razorpay_key_id if cfg.is_razorpay_configured else None,
        "supportedMethods": ["upi", "card", "netbanking", "wallet"] if cfg.is_razorpay_configured else [],
        "plans": plans,
    }


def _plan_price_inr(plan_code: str, cfg: Settings) -> int:
    if plan_code == "student_basic":
        return int(cfg.basic_plan_price_inr)
    if plan_code == "student_pro":
        return int(cfg.pro_plan_price_inr)
    raise DatabaseValidationError(f"Unsupported paid plan: {plan_code}")


def activate_trial_on_registration(
    student_id: int,
    email: Optional[str],
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Activate 15-day free trial for an eligible newly registered student."""
    cfg = settings or get_settings()
    ensure_database_initialized(db_path)
    now_dt = _utc_now()
    now_iso = _to_iso(now_dt)
    expiry_iso = _to_iso(now_dt + timedelta(days=int(cfg.trial_days)))
    canon = canonicalize_email_for_trial(email)

    with transaction(db_path) as conn:
        existing_sub = conn.execute(
            "SELECT * FROM student_subscriptions WHERE student_id = ?;",
            (student_id,),
        ).fetchone()
        if existing_sub is not None:
            return get_student_subscription_status(student_id, settings=cfg, db_path=db_path)

        prior_claim = (
            conn.execute(
                "SELECT id, student_id FROM trial_claims WHERE canonical_email = ?;",
                (canon,),
            ).fetchone()
            if canon
            else None
        )

        if prior_claim is not None:
            conn.execute(
                """
                INSERT INTO student_subscriptions (
                    student_id, plan_code, status, trial_started_at, trial_expires_at,
                    trial_consumed, cancellation_policy, provider, created_at, updated_at
                )
                VALUES (?, 'free_trial', 'expired', NULL, NULL, 1, ?, 'system', ?, ?);
                """,
                (student_id, cfg.subscription_cancellation_policy, now_iso, now_iso),
            )
        else:
            conn.execute(
                """
                INSERT INTO student_subscriptions (
                    student_id, plan_code, status, trial_started_at, trial_expires_at,
                    trial_consumed, cancellation_policy, provider, created_at, updated_at
                )
                VALUES (?, 'free_trial', 'trialing', ?, ?, 1, ?, 'system', ?, ?);
                """,
                (
                    student_id,
                    now_iso,
                    expiry_iso,
                    cfg.subscription_cancellation_policy,
                    now_iso,
                    now_iso,
                ),
            )
            if canon:
                conn.execute(
                    "INSERT INTO trial_claims (canonical_email, student_id, claimed_at) VALUES (?, ?, ?);",
                    (canon, student_id, now_iso),
                )

    return get_student_subscription_status(student_id, settings=cfg, db_path=db_path)


def _format_transaction_row(r: Any, cfg: Settings) -> dict[str, Any]:
    verified = bool(r["signature_verified"])
    status_val = str(r["status"])
    tax_paise = int(r["tax_paise"] or 0)
    plan_code = r["plan_code"] or "student_pro"
    return {
        "id": str(r["id"]),
        "provider": str(r["provider"]),
        "orderId": str(r["provider_order_id"]),
        "paymentId": str(r["provider_payment_id"]),
        "planCode": str(plan_code),
        "planName": _plan_display_name(str(plan_code), cfg),
        "receiptNumber": r["receipt_number"],
        "signatureVerified": verified,
        "amountInr": round(int(r["amount_paise"]) / 100, 2),
        "taxInr": round(tax_paise / 100, 2),
        "currency": str(r["currency"]),
        "status": status_val,
        "method": str(r["method"]),
        "failureReason": r["failure_reason"],
        "eventType": str(r["raw_event_type"]),
        "billingName": r["billing_name"],
        "billingEmail": r["billing_email"],
        "billingAddress": r["billing_address"],
        "billingState": r["billing_state"],
        "billingPincode": r["billing_pincode"],
        "invoiceAvailable": bool(verified and status_val == "captured" and r["receipt_number"]),
        "createdAt": str(r["created_at"]),
    }


def get_student_subscription_status(
    student_id: int,
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Compute real backend-enforced subscription/trial status & verified billing history."""
    cfg = settings or get_settings()
    ensure_database_initialized(db_path)
    now_dt = _utc_now()
    now_iso = _to_iso(now_dt)

    with transaction(db_path) as conn:
        student = conn.execute(
            """
            SELECT id, name, email, is_demo, billing_address, billing_state, billing_pincode
            FROM students WHERE id = ?;
            """,
            (student_id,),
        ).fetchone()
        if student is None:
            raise RecordNotFoundError(f"Student id={student_id} not found.")

        is_demo = bool(student["is_demo"])
        billing_profile = {
            "name": str(student["name"] or ""),
            "email": str(student["email"] or ""),
            "address": str(student["billing_address"] or ""),
            "state": str(student["billing_state"] or ""),
            "pincode": str(student["billing_pincode"] or ""),
        }
        if is_demo:
            conn.execute(
                """
                INSERT OR IGNORE INTO student_subscriptions (
                    student_id, plan_code, status, trial_consumed, cancellation_policy, provider, created_at, updated_at
                )
                VALUES (?, 'demo', 'demo', 0, ?, 'system', ?, ?);
                """,
                (student_id, cfg.subscription_cancellation_policy, now_iso, now_iso),
            )
            return {
                "studentId": str(student_id),
                "isDemo": True,
                "planCode": "demo",
                "planName": "Demo Workspace Sandbox",
                "status": "demo",
                "hasAccess": True,
                "isTrial": False,
                "trialEligible": False,
                "trialDaysRemaining": 0,
                "trialApproachingExpiry": False,
                "trialStartedAt": None,
                "trialExpiresAt": None,
                "currentPeriodStart": None,
                "currentPeriodEnd": None,
                "renewalAmountInr": 0,
                "cancelAtPeriodEnd": False,
                "cancelledAt": None,
                "cancellationPolicy": cfg.subscription_cancellation_policy,
                "policyExplanation": "Demo accounts remain isolated from paid billing & real subscriptions.",
                "livePaymentsEnabled": cfg.is_razorpay_configured,
                "razorpayMode": cfg.razorpay_mode,
                "sandboxMode": bool(cfg.payment_sandbox_mode and cfg.app_env != "production"),
                "billingProfile": billing_profile,
                "billingHistory": [],
            }

        sub = conn.execute(
            "SELECT * FROM student_subscriptions WHERE student_id = ?;",
            (student_id,),
        ).fetchone()

        if sub is None:
            canon = canonicalize_email_for_trial(student["email"])
            prior = (
                conn.execute(
                    "SELECT id FROM trial_claims WHERE canonical_email = ?;",
                    (canon,),
                ).fetchone()
                if canon
                else None
            )
            if prior is not None:
                conn.execute(
                    """
                    INSERT INTO student_subscriptions (
                        student_id, plan_code, status, trial_consumed, cancellation_policy, provider, created_at, updated_at
                    )
                    VALUES (?, 'free_trial', 'expired', 1, ?, 'system', ?, ?);
                    """,
                    (student_id, cfg.subscription_cancellation_policy, now_iso, now_iso),
                )
            else:
                exp_iso = _to_iso(now_dt + timedelta(days=int(cfg.trial_days)))
                conn.execute(
                    """
                    INSERT INTO student_subscriptions (
                        student_id, plan_code, status, trial_started_at, trial_expires_at,
                        trial_consumed, cancellation_policy, provider, created_at, updated_at
                    )
                    VALUES (?, 'free_trial', 'trialing', ?, ?, 1, ?, 'system', ?, ?);
                    """,
                    (student_id, now_iso, exp_iso, cfg.subscription_cancellation_policy, now_iso, now_iso),
                )
                if canon:
                    conn.execute(
                        "INSERT INTO trial_claims (canonical_email, student_id, claimed_at) VALUES (?, ?, ?);",
                        (canon, student_id, now_iso),
                    )
            sub = conn.execute(
                "SELECT * FROM student_subscriptions WHERE student_id = ?;",
                (student_id,),
            ).fetchone()

        assert sub is not None
        plan_code = str(sub["plan_code"])
        status_val = str(sub["status"])
        trial_expires_dt = _parse_iso(sub["trial_expires_at"])
        period_end_dt = _parse_iso(sub["current_period_end"])
        cancel_at_period_end = bool(sub["cancel_at_period_end"])
        policy = str(sub["cancellation_policy"] or cfg.subscription_cancellation_policy)

        if status_val == "trialing":
            if trial_expires_dt is None or now_dt >= trial_expires_dt:
                status_val = "expired"
                conn.execute(
                    "UPDATE student_subscriptions SET status = 'expired', updated_at = ? WHERE student_id = ?;",
                    (now_iso, student_id),
                )
        elif status_val in {"active", "cancelled"} and plan_code in {"student_basic", "student_pro"}:
            if period_end_dt is not None and now_dt >= period_end_dt:
                status_val = "expired" if status_val == "active" else "cancelled"
                if str(sub["status"]) != status_val:
                    conn.execute(
                        "UPDATE student_subscriptions SET status = ?, updated_at = ? WHERE student_id = ?;",
                        (status_val, now_iso, student_id),
                    )

        trial_days_rem = 0
        if status_val == "trialing" and trial_expires_dt is not None:
            remaining_sec = max(0.0, (trial_expires_dt - now_dt).total_seconds())
            trial_days_rem = max(0, int((remaining_sec + 86399) // 86400))

        has_access = False
        if status_val in {"trialing", "active"}:
            has_access = True
        elif status_val == "cancelled" and cancel_at_period_end and period_end_dt is not None:
            has_access = now_dt < period_end_dt

        tx_rows = conn.execute(
            """
            SELECT pt.id, pt.provider, pt.provider_order_id, pt.provider_payment_id, pt.signature_verified,
                   pt.amount_paise, pt.tax_paise, pt.currency, pt.status, pt.method, pt.failure_reason,
                   pt.raw_event_type, pt.created_at, pt.receipt_number,
                   COALESCE(pt.plan_code, po.plan_code) AS plan_code,
                   COALESCE(pt.billing_name, po.billing_name) AS billing_name,
                   COALESCE(pt.billing_email, po.billing_email) AS billing_email,
                   COALESCE(pt.billing_address, po.billing_address) AS billing_address,
                   COALESCE(pt.billing_state, po.billing_state) AS billing_state,
                   COALESCE(pt.billing_pincode, po.billing_pincode) AS billing_pincode
            FROM payment_transactions pt
            LEFT JOIN payment_orders po ON po.id = pt.order_id
            WHERE pt.student_id = ?
            ORDER BY pt.id DESC LIMIT 50;
            """,
            (student_id,),
        ).fetchall()
        billing_history = [_format_transaction_row(r, cfg) for r in tx_rows]

    renewal_inr = (
        _plan_price_inr(plan_code, cfg)
        if plan_code in {"student_basic", "student_pro"} and status_val == "active" and not cancel_at_period_end
        else 0
    )

    if policy == "immediate":
        policy_msg = "Cancellation takes effect immediately and halts renewal charges."
    else:
        policy_msg = (
            "Cancellation stops future renewal while preserving full access until the end of the active billing period."
        )

    return {
        "studentId": str(student_id),
        "isDemo": False,
        "planCode": plan_code,
        "planName": _plan_display_name(plan_code, cfg),
        "status": status_val,
        "hasAccess": has_access,
        "isTrial": status_val == "trialing",
        "trialEligible": not bool(sub["trial_consumed"]),
        "trialDaysRemaining": trial_days_rem,
        "trialApproachingExpiry": status_val == "trialing" and 0 < trial_days_rem <= 3,
        "trialStartedAt": sub["trial_started_at"],
        "trialExpiresAt": sub["trial_expires_at"],
        "currentPeriodStart": sub["current_period_start"],
        "currentPeriodEnd": sub["current_period_end"],
        "renewalAmountInr": renewal_inr,
        "cancelAtPeriodEnd": cancel_at_period_end,
        "cancelledAt": sub["cancelled_at"],
        "cancellationPolicy": policy,
        "policyExplanation": policy_msg,
        "livePaymentsEnabled": cfg.is_razorpay_configured,
        "razorpayMode": cfg.razorpay_mode,
        "sandboxMode": bool(cfg.payment_sandbox_mode and cfg.app_env != "production"),
        "billingProfile": billing_profile,
        "billingHistory": billing_history,
    }


def _sandbox_signing_secret(cfg: Settings) -> str:
    return cfg.auth_secret_key or "conceptbridge-local-sandbox-secret"


def compute_sandbox_signature(order_id: str, payment_id: str, settings: Optional[Settings] = None) -> str:
    cfg = settings or get_settings()
    msg = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(_sandbox_signing_secret(cfg).encode("utf-8"), msg, hashlib.sha256).hexdigest()


def create_checkout_order(
    student_id: int,
    plan_code: str,
    *,
    billing_name: Optional[str] = None,
    billing_email: Optional[str] = None,
    billing_address: Optional[str] = None,
    billing_state: Optional[str] = None,
    billing_pincode: Optional[str] = None,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Create a backend payment order via Razorpay API or explicit non-production sandbox."""
    cfg = settings or get_settings()
    ensure_database_initialized(db_path)

    with transaction(db_path) as conn:
        st = conn.execute(
            "SELECT name, email, is_demo FROM students WHERE id = ?;",
            (student_id,),
        ).fetchone()
        if st is None:
            raise RecordNotFoundError(f"Student id={student_id} not found.")
        if bool(st["is_demo"]):
            raise DatabaseValidationError(
                "Demo accounts cannot purchase subscriptions. Please sign in or register a student account."
            )
        resolved_name = (billing_name or st["name"] or "").strip()[:120]
        resolved_email = (billing_email or st["email"] or "").strip()[:160]
        resolved_addr = (billing_address or "").strip()[:300]
        resolved_state = (billing_state or "").strip()[:80]
        resolved_pin = (billing_pincode or "").strip()[:16]

        if billing_address is not None or billing_state is not None or billing_pincode is not None:
            conn.execute(
                """
                UPDATE students
                SET billing_address = ?, billing_state = ?, billing_pincode = ?
                WHERE id = ?;
                """,
                (resolved_addr or None, resolved_state or None, resolved_pin or None, student_id),
            )

    base_inr = _plan_price_inr(plan_code, cfg)
    base_paise = base_inr * 100
    tax_paise = int(round(base_paise * float(cfg.tax_rate_percent) / 100.0))
    total_paise = base_paise + tax_paise
    tax_inr = round(tax_paise / 100.0, 2)
    total_inr = round(total_paise / 100.0, 2)
    receipt = f"cb_{student_id}_{plan_code}_{secrets.token_hex(4)}"
    now_dt = _utc_now()
    now_iso = _to_iso(now_dt)
    next_billing_iso = _to_iso(now_dt + timedelta(days=30))

    use_live_razorpay = cfg.is_razorpay_configured
    use_sandbox = (not use_live_razorpay) and bool(
        cfg.payment_sandbox_mode and cfg.app_env != "production"
    )

    if not use_live_razorpay and not use_sandbox:
        raise PaymentConfigurationError(
            "Payment Setup Required: Razorpay credentials (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET) are not configured on this server."
        )

    provider_order_id: str
    if use_live_razorpay:
        assert cfg.razorpay_key_id and cfg.razorpay_key_secret
        try:
            resp = httpx.post(
                "https://api.razorpay.com/v1/orders",
                auth=(cfg.razorpay_key_id, cfg.razorpay_key_secret),
                json={
                    "amount": total_paise,
                    "currency": "INR",
                    "receipt": receipt,
                    "notes": {
                        "student_id": str(student_id),
                        "plan_code": plan_code,
                        "razorpay_mode": cfg.razorpay_mode,
                    },
                },
                timeout=15.0,
            )
            if resp.status_code >= 400:
                raise PaymentConfigurationError(
                    f"Razorpay order creation failed with status {resp.status_code}."
                )
            data = resp.json()
            provider_order_id = str(data["id"])
        except httpx.HTTPError as exc:
            raise PaymentConfigurationError("Unable to reach Razorpay order API right now.") from exc
    else:
        provider_order_id = f"order_sandbox_{secrets.token_hex(8)}"

    with transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO payment_orders (
                student_id, plan_code, provider, provider_order_id, amount_paise,
                tax_paise, total_paise, currency, status, receipt, is_sandbox,
                billing_name, billing_email, billing_address, billing_state, billing_pincode,
                created_at, updated_at
            )
            VALUES (?, ?, 'razorpay', ?, ?, ?, ?, 'INR', 'created', ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                student_id,
                plan_code,
                provider_order_id,
                total_paise,
                tax_paise,
                total_paise,
                receipt,
                1 if use_sandbox else 0,
                resolved_name,
                resolved_email,
                resolved_addr,
                resolved_state,
                resolved_pin,
                now_iso,
                now_iso,
            ),
        )

    log_event(
        f"Created payment order {provider_order_id} plan={plan_code} sandbox={use_sandbox} student_id={student_id}",
        logger_name="payments",
    )
    return {
        "provider": "razorpay",
        "mode": "sandbox" if use_sandbox else cfg.razorpay_mode,
        "isSandbox": use_sandbox,
        "keyId": cfg.razorpay_key_id if use_live_razorpay else "rzp_sandbox_local",
        "orderId": provider_order_id,
        "baseAmountInr": base_inr,
        "taxRatePercent": float(cfg.tax_rate_percent),
        "taxAmountInr": tax_inr,
        "amountPaise": total_paise,
        "amountInr": total_inr,
        "currency": "INR",
        "planCode": plan_code,
        "planName": _plan_display_name(plan_code, cfg),
        "billingPeriod": "monthly",
        "nextBillingDate": next_billing_iso,
        "receipt": receipt,
        "supportedMethods": ["upi", "card", "netbanking", "wallet"],
        "billingDetails": {
            "name": resolved_name,
            "email": resolved_email,
            "address": resolved_addr,
            "state": resolved_state,
            "pincode": resolved_pin,
        },
    }


def get_checkout_order_status(
    student_id: int,
    order_id: str,
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Return authoritative backend order state for payment verification polling."""
    cfg = settings or get_settings()
    ensure_database_initialized(db_path)

    with transaction(db_path) as conn:
        order = conn.execute(
            "SELECT * FROM payment_orders WHERE provider_order_id = ? AND student_id = ?;",
            (order_id.strip(), student_id),
        ).fetchone()
        if order is None:
            raise RecordNotFoundError("Payment order not found for authenticated student.")
        tx = conn.execute(
            """
            SELECT * FROM payment_transactions
            WHERE order_id = ? AND student_id = ?
            ORDER BY id DESC LIMIT 1;
            """,
            (int(order["id"]), student_id),
        ).fetchone()

    sub = get_student_subscription_status(student_id, settings=cfg, db_path=db_path)
    return {
        "orderId": str(order["provider_order_id"]),
        "planCode": str(order["plan_code"]),
        "planName": _plan_display_name(str(order["plan_code"]), cfg),
        "orderStatus": str(order["status"]),
        "amountInr": round(int(order["amount_paise"]) / 100.0, 2),
        "failureReason": order["failure_reason"],
        "verified": bool(tx and tx["signature_verified"] and order["status"] == "paid"),
        "paymentId": str(tx["provider_payment_id"]) if tx else None,
        "receiptNumber": tx["receipt_number"] if tx else None,
        "subscription": sub,
    }


def cancel_checkout_order(
    student_id: int,
    order_id: str,
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Mark an unpaid created order as cancelled without activating any subscription."""
    cfg = settings or get_settings()
    ensure_database_initialized(db_path)
    now_iso = _to_iso(_utc_now())

    with transaction(db_path) as conn:
        order = conn.execute(
            "SELECT * FROM payment_orders WHERE provider_order_id = ? AND student_id = ?;",
            (order_id.strip(), student_id),
        ).fetchone()
        if order is None:
            raise RecordNotFoundError("Payment order not found for authenticated student.")
        if str(order["status"]) == "created":
            conn.execute(
                "UPDATE payment_orders SET status = 'cancelled', updated_at = ? WHERE id = ?;",
                (now_iso, int(order["id"])),
            )

    return {
        "ok": True,
        "orderId": order_id.strip(),
        "orderStatus": "cancelled",
        "subscription": get_student_subscription_status(student_id, settings=cfg, db_path=db_path),
    }


def record_checkout_failure(
    student_id: int,
    order_id: str,
    *,
    reason: str = "",
    payment_id: str = "",
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Record a gateway-reported checkout failure cleanly without activating a paid plan."""
    cfg = settings or get_settings()
    ensure_database_initialized(db_path)
    now_iso = _to_iso(_utc_now())
    clean_reason = (reason or "Payment failed during Razorpay checkout.").strip()[:240]

    with transaction(db_path) as conn:
        order = conn.execute(
            "SELECT * FROM payment_orders WHERE provider_order_id = ? AND student_id = ?;",
            (order_id.strip(), student_id),
        ).fetchone()
        if order is None:
            raise RecordNotFoundError("Payment order not found for authenticated student.")
        if str(order["status"]) != "paid":
            conn.execute(
                "UPDATE payment_orders SET status = 'failed', failure_reason = ?, updated_at = ? WHERE id = ?;",
                (clean_reason, now_iso, int(order["id"])),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO payment_transactions (
                    student_id, order_id, provider, provider_order_id, provider_payment_id,
                    plan_code, tax_paise, signature_verified, amount_paise, currency, status, method,
                    failure_reason, raw_event_type, billing_name, billing_email, billing_address,
                    billing_state, billing_pincode, created_at
                )
                VALUES (?, ?, 'razorpay', ?, ?, ?, ?, 0, ?, ?, 'failed', 'razorpay', ?, 'checkout.failed', ?, ?, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    int(order["id"]),
                    order_id.strip(),
                    (payment_id or f"pay_gwfail_{secrets.token_hex(6)}")[:120],
                    str(order["plan_code"]),
                    int(order["tax_paise"] or 0),
                    int(order["amount_paise"]),
                    str(order["currency"]),
                    clean_reason,
                    order["billing_name"],
                    order["billing_email"],
                    order["billing_address"],
                    order["billing_state"],
                    order["billing_pincode"],
                    now_iso,
                ),
            )

    return {
        "ok": True,
        "orderId": order_id.strip(),
        "orderStatus": "failed",
        "failureReason": clean_reason,
        "subscription": get_student_subscription_status(student_id, settings=cfg, db_path=db_path),
    }


def verify_and_capture_payment(
    student_id: int,
    *,
    order_id: str,
    payment_id: str,
    signature: str,
    simulate_failure_reason: Optional[str] = None,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Verify Razorpay/sandbox HMAC signature server-side and activate subscription on success only."""
    cfg = settings or get_settings()
    ensure_database_initialized(db_path)
    now_dt = _utc_now()
    now_iso = _to_iso(now_dt)

    with transaction(db_path) as conn:
        order = conn.execute(
            "SELECT * FROM payment_orders WHERE provider_order_id = ? AND student_id = ?;",
            (order_id.strip(), student_id),
        ).fetchone()
        if order is None:
            raise RecordNotFoundError("Payment order not found for authenticated student.")

        is_sandbox = bool(order["is_sandbox"])
        if is_sandbox and cfg.app_env == "production":
            raise PaymentVerificationError("Sandbox payments are disabled in production.")

        if simulate_failure_reason:
            reason = simulate_failure_reason.strip()[:240]
            conn.execute(
                "UPDATE payment_orders SET status = 'failed', failure_reason = ?, updated_at = ? WHERE id = ?;",
                (reason, now_iso, int(order["id"])),
            )
            conn.execute(
                """
                INSERT INTO payment_transactions (
                    student_id, order_id, provider, provider_order_id, provider_payment_id,
                    plan_code, tax_paise, signature_verified, amount_paise, currency, status, method,
                    failure_reason, raw_event_type, billing_name, billing_email, billing_address,
                    billing_state, billing_pincode, created_at
                )
                VALUES (?, ?, 'razorpay', ?, ?, ?, ?, 0, ?, ?, 'failed', ?, ?, 'payment.failed', ?, ?, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    int(order["id"]),
                    order_id,
                    payment_id or f"pay_fail_{secrets.token_hex(6)}",
                    str(order["plan_code"]),
                    int(order["tax_paise"] or 0),
                    int(order["amount_paise"]),
                    str(order["currency"]),
                    "sandbox" if is_sandbox else "razorpay",
                    reason,
                    order["billing_name"],
                    order["billing_email"],
                    order["billing_address"],
                    order["billing_state"],
                    order["billing_pincode"],
                    now_iso,
                ),
            )
            raise PaymentVerificationError(reason)

        if is_sandbox:
            expected_sig = compute_sandbox_signature(order_id, payment_id, settings=cfg)
        else:
            if not cfg.razorpay_key_secret:
                raise PaymentConfigurationError("Razorpay secret is not configured.")
            payload_msg = f"{order_id}|{payment_id}".encode("utf-8")
            expected_sig = hmac.new(
                cfg.razorpay_key_secret.encode("utf-8"), payload_msg, hashlib.sha256
            ).hexdigest()

        if not signature or not hmac.compare_digest(expected_sig, signature.strip()):
            conn.execute(
                "UPDATE payment_orders SET status = 'failed', failure_reason = ?, updated_at = ? WHERE id = ?;",
                ("Signature verification failed.", now_iso, int(order["id"])),
            )
            conn.execute(
                """
                INSERT INTO payment_transactions (
                    student_id, order_id, provider, provider_order_id, provider_payment_id,
                    plan_code, tax_paise, signature_verified, amount_paise, currency, status, method,
                    failure_reason, raw_event_type, billing_name, billing_email, billing_address,
                    billing_state, billing_pincode, created_at
                )
                VALUES (?, ?, 'razorpay', ?, ?, ?, ?, 0, ?, ?, 'failed', ?, ?, 'signature.mismatch', ?, ?, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    int(order["id"]),
                    order_id,
                    payment_id or f"pay_sigfail_{secrets.token_hex(6)}",
                    str(order["plan_code"]),
                    int(order["tax_paise"] or 0),
                    int(order["amount_paise"]),
                    str(order["currency"]),
                    "sandbox" if is_sandbox else "razorpay",
                    "Invalid payment signature.",
                    order["billing_name"],
                    order["billing_email"],
                    order["billing_address"],
                    order["billing_state"],
                    order["billing_pincode"],
                    now_iso,
                ),
            )
            raise PaymentVerificationError("Payment signature verification failed. Subscription was not activated.")

        period_end_iso = _to_iso(now_dt + timedelta(days=30))
        plan_code = str(order["plan_code"])
        receipt_num = f"CB-INV-{now_dt.strftime('%Y%m%d')}-{int(order['id']):05d}"

        conn.execute(
            "UPDATE payment_orders SET status = 'paid', failure_reason = NULL, updated_at = ? WHERE id = ?;",
            (now_iso, int(order["id"])),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO payment_transactions (
                student_id, order_id, provider, provider_order_id, provider_payment_id,
                plan_code, tax_paise, receipt_number, signature_verified, amount_paise, currency,
                status, method, failure_reason, raw_event_type, billing_name, billing_email,
                billing_address, billing_state, billing_pincode, created_at
            )
            VALUES (?, ?, 'razorpay', ?, ?, ?, ?, ?, 1, ?, ?, 'captured', ?, NULL, 'checkout.verified', ?, ?, ?, ?, ?, ?);
            """,
            (
                student_id,
                int(order["id"]),
                order_id,
                payment_id,
                plan_code,
                int(order["tax_paise"] or 0),
                receipt_num,
                int(order["amount_paise"]),
                str(order["currency"]),
                "sandbox" if is_sandbox else "razorpay",
                order["billing_name"],
                order["billing_email"],
                order["billing_address"],
                order["billing_state"],
                order["billing_pincode"],
                now_iso,
            ),
        )
        conn.execute(
            """
            INSERT INTO student_subscriptions (
                student_id, plan_code, status, trial_consumed, current_period_start, current_period_end,
                cancel_at_period_end, cancelled_at, cancellation_policy, provider, created_at, updated_at
            )
            VALUES (?, ?, 'active', 1, ?, ?, 0, NULL, ?, 'razorpay', ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                plan_code = excluded.plan_code,
                status = 'active',
                trial_consumed = 1,
                current_period_start = excluded.current_period_start,
                current_period_end = excluded.current_period_end,
                cancel_at_period_end = 0,
                cancelled_at = NULL,
                provider = 'razorpay',
                updated_at = excluded.updated_at;
            """,
            (
                student_id,
                plan_code,
                now_iso,
                period_end_iso,
                cfg.subscription_cancellation_policy,
                now_iso,
                now_iso,
            ),
        )

    log_event(f"Verified payment {payment_id} for student_id={student_id} plan={plan_code}", logger_name="payments")
    return get_student_subscription_status(student_id, settings=cfg, db_path=db_path)


def process_razorpay_webhook(
    raw_body: bytes,
    signature_header: Optional[str],
    event_id_header: Optional[str] = None,
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Verify X-Razorpay-Signature webhook and idempotently synchronize subscription state."""
    cfg = settings or get_settings()
    if not cfg.razorpay_webhook_secret:
        raise PaymentConfigurationError("Razorpay webhook secret is not configured.")
    if not signature_header:
        raise PaymentVerificationError("Missing X-Razorpay-Signature header.")

    expected = hmac.new(
        cfg.razorpay_webhook_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature_header.strip()):
        raise PaymentVerificationError("Invalid webhook signature.")

    try:
        event = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise DatabaseValidationError("Malformed webhook JSON payload.") from exc

    ev_type = str(event.get("event") or "")
    pay_entity = (((event.get("payload") or {}).get("payment") or {}).get("entity") or {})
    order_id = str(pay_entity.get("order_id") or "")
    payment_id = str(pay_entity.get("id") or "")
    payload_hash = hashlib.sha256(raw_body).hexdigest()
    dedup_key = (
        (event_id_header or "").strip()
        or str(event.get("id") or "").strip()
        or f"{ev_type}:{order_id}:{payment_id}:{payload_hash[:24]}"
    )

    now_dt = _utc_now()
    now_iso = _to_iso(now_dt)

    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO payment_webhook_events (
                event_id, event_type, provider_order_id, provider_payment_id, payload_hash, processed_at
            )
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (dedup_key, ev_type, order_id or None, payment_id or None, payload_hash, now_iso),
        )
        if cur.rowcount == 0:
            return {"ok": True, "event": ev_type, "duplicate": True}

        if order_id:
            order = conn.execute(
                "SELECT * FROM payment_orders WHERE provider_order_id = ?;",
                (order_id,),
            ).fetchone()
            if order is not None:
                sid = int(order["student_id"])
                if ev_type == "payment.captured" and payment_id:
                    receipt_num = f"CB-INV-{now_dt.strftime('%Y%m%d')}-{int(order['id']):05d}"
                    conn.execute(
                        "UPDATE payment_orders SET status = 'paid', failure_reason = NULL, updated_at = ? WHERE id = ?;",
                        (now_iso, int(order["id"])),
                    )
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO payment_transactions (
                            student_id, order_id, provider, provider_order_id, provider_payment_id,
                            plan_code, tax_paise, receipt_number, signature_verified, amount_paise, currency,
                            status, method, raw_event_type, billing_name, billing_email,
                            billing_address, billing_state, billing_pincode, created_at
                        )
                        VALUES (?, ?, 'razorpay', ?, ?, ?, ?, ?, 1, ?, ?, 'captured', ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            sid,
                            int(order["id"]),
                            order_id,
                            payment_id,
                            str(order["plan_code"]),
                            int(order["tax_paise"] or 0),
                            receipt_num,
                            int(order["amount_paise"]),
                            str(order["currency"]),
                            str(pay_entity.get("method") or "webhook"),
                            ev_type,
                            order["billing_name"],
                            order["billing_email"],
                            order["billing_address"],
                            order["billing_state"],
                            order["billing_pincode"],
                            now_iso,
                        ),
                    )
                    period_end_iso = _to_iso(now_dt + timedelta(days=30))
                    conn.execute(
                        """
                        UPDATE student_subscriptions
                        SET plan_code = ?, status = 'active', current_period_start = ?,
                            current_period_end = ?, cancel_at_period_end = 0, updated_at = ?
                        WHERE student_id = ?;
                        """,
                        (str(order["plan_code"]), now_iso, period_end_iso, now_iso, sid),
                    )
                elif ev_type == "payment.failed":
                    err_desc = str(pay_entity.get("error_description") or "Payment failed")
                    conn.execute(
                        "UPDATE payment_orders SET status = 'failed', failure_reason = ?, updated_at = ? WHERE id = ?;",
                        (err_desc[:240], now_iso, int(order["id"])),
                    )
                    if payment_id:
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO payment_transactions (
                                student_id, order_id, provider, provider_order_id, provider_payment_id,
                                plan_code, tax_paise, signature_verified, amount_paise, currency, status, method,
                                failure_reason, raw_event_type, billing_name, billing_email,
                                billing_address, billing_state, billing_pincode, created_at
                            )
                            VALUES (?, ?, 'razorpay', ?, ?, ?, ?, 1, ?, ?, 'failed', 'webhook', ?, ?, ?, ?, ?, ?, ?, ?);
                            """,
                            (
                                sid,
                                int(order["id"]),
                                order_id,
                                payment_id,
                                str(order["plan_code"]),
                                int(order["tax_paise"] or 0),
                                int(order["amount_paise"]),
                                str(order["currency"]),
                                err_desc[:240],
                                ev_type,
                                order["billing_name"],
                                order["billing_email"],
                                order["billing_address"],
                                order["billing_state"],
                                order["billing_pincode"],
                                now_iso,
                            ),
                        )
                elif ev_type == "refund.processed" and payment_id:
                    conn.execute(
                        "UPDATE payment_transactions SET status = 'refunded' WHERE provider_payment_id = ?;",
                        (payment_id,),
                    )

    return {"ok": True, "event": ev_type, "duplicate": False}


def cancel_student_subscription(
    student_id: int,
    *,
    reason: str = "",
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Cancel an active subscription or trial according to backend policy."""
    cfg = settings or get_settings()
    ensure_database_initialized(db_path)
    now_iso = _to_iso(_utc_now())

    with transaction(db_path) as conn:
        sub = conn.execute(
            "SELECT * FROM student_subscriptions WHERE student_id = ?;",
            (student_id,),
        ).fetchone()
        if sub is None:
            raise RecordNotFoundError("No active subscription record found.")
        plan_code = str(sub["plan_code"])
        status_val = str(sub["status"])
        if plan_code == "demo":
            raise DatabaseValidationError("Demo accounts do not have a paid subscription to cancel.")
        if status_val == "expired":
            raise DatabaseValidationError("Your free trial or subscription has already expired.")

        policy = cfg.subscription_cancellation_policy
        if status_val == "trialing" or policy == "immediate":
            conn.execute(
                """
                UPDATE student_subscriptions
                SET status = 'cancelled', cancel_at_period_end = 0, cancelled_at = ?,
                    cancellation_policy = ?, updated_at = ?
                WHERE student_id = ?;
                """,
                (now_iso, "immediate" if status_val == "trialing" else policy, now_iso, student_id),
            )
        else:
            conn.execute(
                """
                UPDATE student_subscriptions
                SET status = 'cancelled', cancel_at_period_end = 1, cancelled_at = ?,
                    cancellation_policy = ?, updated_at = ?
                WHERE student_id = ?;
                """,
                (now_iso, policy, now_iso, student_id),
            )

    log_event(
        f"Cancelled subscription student_id={student_id} reason={reason[:80]}",
        logger_name="payments",
    )
    return get_student_subscription_status(student_id, settings=cfg, db_path=db_path)
