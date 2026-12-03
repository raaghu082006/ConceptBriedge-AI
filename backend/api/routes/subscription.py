"""Subscription plans, 15-day trial status, Razorpay checkout/verification, and cancellation."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from api.dependencies import (
    AuthenticatedContext,
    get_api_settings,
    get_current_auth_context,
    get_db_path,
)
from config.settings import Settings
from database.subscription_ops import (
    PaymentConfigurationError,
    PaymentVerificationError,
    cancel_checkout_order,
    cancel_student_subscription,
    compute_sandbox_signature,
    create_checkout_order,
    get_checkout_order_status,
    get_configured_plans,
    get_student_subscription_status,
    process_razorpay_webhook,
    record_checkout_failure,
    verify_and_capture_payment,
)

router = APIRouter(prefix="/api/subscription", tags=["Subscription & Billing"])


class CheckoutRequest(BaseModel):
    planCode: Literal["student_basic", "student_pro"]
    billingName: Optional[str] = Field(default=None, max_length=120)
    billingEmail: Optional[str] = Field(default=None, max_length=160)
    billingAddress: Optional[str] = Field(default=None, max_length=300)
    billingState: Optional[str] = Field(default=None, max_length=80)
    billingPincode: Optional[str] = Field(default=None, max_length=16)


class VerifyPaymentRequest(BaseModel):
    orderId: str = Field(min_length=3, max_length=120)
    paymentId: str = Field(default="", max_length=120)
    signature: str = Field(default="", max_length=256)
    simulateFailureReason: Optional[str] = Field(default=None, max_length=240)
    useSandboxAutoSign: bool = False


class CancelSubscriptionRequest(BaseModel):
    reason: str = Field(default="", max_length=240)


class OrderFailureRequest(BaseModel):
    reason: str = Field(default="", max_length=240)
    paymentId: str = Field(default="", max_length=120)


@router.get("/plans", summary="List backend-configured subscription plans and trial rules")
def list_plans(settings: Settings = Depends(get_api_settings)) -> dict:
    return get_configured_plans(settings)


@router.get("/status", summary="Get authenticated student's subscription, trial days, and billing history")
def get_subscription_status_route(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> dict:
    return get_student_subscription_status(
        ctx.student_id,
        settings=settings,
        db_path=db_path,
    )


@router.post("/checkout", summary="Create a Razorpay or non-production sandbox payment order")
def create_checkout(
    payload: CheckoutRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> dict:
    try:
        return create_checkout_order(
            ctx.student_id,
            payload.planCode,
            billing_name=payload.billingName,
            billing_email=payload.billingEmail,
            billing_address=payload.billingAddress,
            billing_state=payload.billingState,
            billing_pincode=payload.billingPincode,
            settings=settings,
            db_path=db_path,
        )
    except PaymentConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.get("/orders/{order_id}", summary="Inspect authoritative backend status of a checkout order")
def get_order_status_route(
    order_id: str,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> dict:
    return get_checkout_order_status(
        ctx.student_id,
        order_id,
        settings=settings,
        db_path=db_path,
    )


@router.post("/orders/{order_id}/cancel", summary="Record cancelled checkout without activating plan")
def cancel_order_route(
    order_id: str,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> dict:
    return cancel_checkout_order(
        ctx.student_id,
        order_id,
        settings=settings,
        db_path=db_path,
    )


@router.post("/orders/{order_id}/fail", summary="Record gateway checkout failure without activating plan")
def fail_order_route(
    order_id: str,
    payload: OrderFailureRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> dict:
    return record_checkout_failure(
        ctx.student_id,
        order_id,
        reason=payload.reason,
        payment_id=payload.paymentId,
        settings=settings,
        db_path=db_path,
    )


@router.post("/verify", summary="Verify Razorpay payment signature and activate subscription")
def verify_payment(
    payload: VerifyPaymentRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> dict:
    order_id = payload.orderId.strip()
    payment_id = payload.paymentId.strip()
    sig = payload.signature.strip()

    if payload.useSandboxAutoSign and settings.payment_sandbox_mode and settings.app_env != "production":
        if not payment_id:
            payment_id = f"pay_sandbox_{order_id[-8:]}"
        if not sig and not payload.simulateFailureReason:
            sig = compute_sandbox_signature(order_id, payment_id, settings=settings)

    try:
        sub = verify_and_capture_payment(
            ctx.student_id,
            order_id=order_id,
            payment_id=payment_id,
            signature=sig,
            simulate_failure_reason=payload.simulateFailureReason,
            settings=settings,
            db_path=db_path,
        )
        return {"ok": True, "subscription": sub}
    except PaymentConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except PaymentVerificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/webhook", summary="Verified Razorpay webhook listener")
async def razorpay_webhook(
    request: Request,
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> dict:
    body = await request.body()
    sig = request.headers.get("x-razorpay-signature")
    event_id = request.headers.get("x-razorpay-event-id")
    try:
        return process_razorpay_webhook(
            body,
            sig,
            event_id_header=event_id,
            settings=settings,
            db_path=db_path,
        )
    except PaymentConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except PaymentVerificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/cancel", summary="Cancel subscription cleanly according to configured policy")
def cancel_subscription(
    payload: CancelSubscriptionRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> dict:
    sub = cancel_student_subscription(
        ctx.student_id,
        reason=payload.reason,
        settings=settings,
        db_path=db_path,
    )
    return {"ok": True, "subscription": sub}
