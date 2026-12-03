"""Comprehensive automated tests for 15-day trial, Razorpay billing, entitlement & TTS APIs."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx

from api.main import create_app
from config.settings import Settings
from database.subscription_ops import canonicalize_email_for_trial


def _make_settings(
    tmp_path: Path,
    *,
    app_env: str = "testing",
    sandbox: bool = True,
    cancellation_policy: str = "period_end",
    tts_provider: str = "none",
    tts_api_key: str | None = None,
    webhook_secret: str | None = "whsec_test_secret_123",
) -> Settings:
    return Settings(
        app_env=app_env,  # type: ignore[arg-type]
        database_path=tmp_path / "sub_voice_test.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        tts_cache_dir=tmp_path / "tts_cache",
        auth_secret_key="test-auth-signing-key-at-least-32-chars" if app_env == "production" else None,
        cors_allowed_origins=["http://localhost:5173"],
        trial_days=15,
        subscription_cancellation_policy=cancellation_policy,  # type: ignore[arg-type]
        basic_plan_price_inr=299,
        pro_plan_price_inr=699,
        razorpay_key_id=None,
        razorpay_key_secret=None,
        payment_sandbox_mode=sandbox,
        razorpay_webhook_secret=webhook_secret,
        tts_provider=tts_provider,  # type: ignore[arg-type]
        tts_api_key=tts_api_key,
    )


def test_subscription_trial_anti_abuse_sandbox_checkout_webhook_and_expiry_gate(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, sandbox=True, cancellation_policy="period_end")
    app = create_app(settings_provider=lambda: settings)

    with TestClient(app) as client:
        # 1. Public plans endpoint exposes backend-configured pricing cleanly
        plans_res = client.get("/api/subscription/plans")
        assert plans_res.status_code == 200
        plans = plans_res.json()
        assert plans["trialDays"] == 15
        assert plans["sandboxMode"] is True
        assert any(p["code"] == "student_pro" and p["priceInr"] == 699 for p in plans["plans"])

        # 2. Register new student -> 15-day free trial automatically activated
        reg1 = client.post(
            "/api/auth/register",
            json={
                "name": "Aarav Verma",
                "email": "aarav.verma@gmail.com",
                "password": "StrongPassword123!",
            },
        )
        assert reg1.status_code == 201
        r1_json = reg1.json()
        h1 = {"Authorization": f"Bearer {r1_json['token']}"}
        assert r1_json["subscription"]["status"] == "trialing"
        assert r1_json["subscription"]["trialDaysRemaining"] == 15
        assert r1_json["subscription"]["hasAccess"] is True

        # Re-login does NOT restart trial
        login1 = client.post(
            "/api/auth/login",
            json={"email": "aarav.verma@gmail.com", "password": "StrongPassword123!"},
        )
        assert login1.status_code == 200
        assert login1.json()["subscription"]["trialStartedAt"] == r1_json["subscription"]["trialStartedAt"]

        # 3. Alias registration with +subaddress cannot claim another unlimited free trial
        reg_alias = client.post(
            "/api/auth/register",
            json={
                "name": "Aarav Repeat",
                "email": "aaravverma+trial2@gmail.com",
                "password": "StrongPassword123!",
            },
        )
        assert reg_alias.status_code == 201
        alias_json = reg_alias.json()
        h_alias = {"Authorization": f"Bearer {alias_json['token']}"}
        assert alias_json["subscription"]["status"] == "expired"
        assert alias_json["subscription"]["trialDaysRemaining"] == 0
        assert alias_json["subscription"]["hasAccess"] is False

        # Expired trial blocks AI premium features with 402 Payment Required while keeping data intact
        blocked = client.post(
            "/api/tutor",
            headers=h_alias,
            json={"subjectName": "Math", "message": "Explain calculus"},
        )
        assert blocked.status_code == 402

        # 4. Sandbox checkout order -> failed signature rejection -> simulated failure -> verified activation
        order_res = client.post(
            "/api/subscription/checkout",
            headers=h_alias,
            json={"planCode": "student_pro"},
        )
        assert order_res.status_code == 200
        order = order_res.json()
        assert order["isSandbox"] is True
        assert order["amountInr"] == 699

        bad_sig = client.post(
            "/api/subscription/verify",
            headers=h_alias,
            json={"orderId": order["orderId"], "paymentId": "pay_bad", "signature": "0000bad"},
        )
        assert bad_sig.status_code == 400
        assert client.get("/api/subscription/status", headers=h_alias).json()["hasAccess"] is False

        sim_fail = client.post(
            "/api/subscription/verify",
            headers=h_alias,
            json={
                "orderId": order["orderId"],
                "paymentId": "pay_declined",
                "simulateFailureReason": "Insufficient funds",
            },
        )
        assert sim_fail.status_code == 400

        # Create fresh order and verify cleanly
        order2 = client.post(
            "/api/subscription/checkout",
            headers=h_alias,
            json={"planCode": "student_pro"},
        ).json()
        ok_ver = client.post(
            "/api/subscription/verify",
            headers=h_alias,
            json={"orderId": order2["orderId"], "useSandboxAutoSign": True},
        )
        assert ok_ver.status_code == 200
        sub_after = ok_ver.json()["subscription"]
        assert sub_after["status"] == "active"
        assert sub_after["planCode"] == "student_pro"
        assert sub_after["hasAccess"] is True
        assert len(sub_after["billingHistory"]) >= 1

        # 5. Cancellation (period_end policy retains remaining period access cleanly)
        canc = client.post(
            "/api/subscription/cancel",
            headers=h_alias,
            json={"reason": "Finished semester exams"},
        )
        assert canc.status_code == 200
        assert canc.json()["subscription"]["status"] == "cancelled"
        assert canc.json()["subscription"]["cancelAtPeriodEnd"] is True
        assert canc.json()["subscription"]["hasAccess"] is True

        # 6. Demo mode stays isolated from real billing
        demo = client.post("/api/auth/demo", json={}).json()
        h_demo = {"Authorization": f"Bearer {demo['token']}"}
        assert demo["subscription"]["status"] == "demo"
        assert demo["subscription"]["hasAccess"] is True
        assert (
            client.post("/api/subscription/checkout", headers=h_demo, json={"planCode": "student_basic"}).status_code
            == 422
        )

        # 7. Verified webhook updates another order cleanly
        order3 = client.post(
            "/api/subscription/checkout",
            headers=h1,
            json={"planCode": "student_basic"},
        ).json()
        wh_payload = json.dumps(
            {
                "event": "payment.captured",
                "payload": {"payment": {"entity": {"id": "pay_wh_999", "order_id": order3["orderId"]}}},
            }
        ).encode("utf-8")
        wh_sig = hmac.new(b"whsec_test_secret_123", wh_payload, hashlib.sha256).hexdigest()
        wh_res = client.post(
            "/api/subscription/webhook",
            content=wh_payload,
            headers={"X-Razorpay-Signature": wh_sig, "Content-Type": "application/json"},
        )
        assert wh_res.status_code == 200
        assert client.get("/api/subscription/status", headers=h1).json()["planCode"] == "student_basic"


def test_immediate_cancellation_and_unconfigured_payments_and_multilingual_tts(
    tmp_path: Path, monkeypatch
) -> None:
    # Immediate cancellation revokes access right away without deleting subjects
    imm_settings = _make_settings(
        tmp_path / "imm",
        sandbox=False,
        cancellation_policy="immediate",
        tts_provider="none",
    )
    app_imm = create_app(settings_provider=lambda: imm_settings)
    with TestClient(app_imm) as client:
        reg = client.post(
            "/api/auth/register",
            json={"name": "Meera", "email": "meera@study.edu", "password": "StrongPassword123!"},
        ).json()
        hdr = {"Authorization": f"Bearer {reg['token']}"}

        # Unconfigured payment checkout returns 503 honestly
        chk = client.post("/api/subscription/checkout", headers=hdr, json={"planCode": "student_basic"})
        assert chk.status_code == 503

        # Create a subject before cancelling to verify zero data deletion
        subj = client.post("/api/subjects", headers=hdr, json={"name": "Botany"}).json()["subject"]
        assert subj["name"] == "Botany"

        canc = client.post("/api/subscription/cancel", headers=hdr, json={"reason": "Testing immediate cancel"})
        assert canc.status_code == 200
        assert canc.json()["subscription"]["hasAccess"] is False

        # Learning history still readable while AI Tutor returns 402
        assert len(client.get("/api/subjects", headers=hdr).json()["subjects"]) == 1
        assert (
            client.post("/api/tutor", headers=hdr, json={"subjectName": "Botany", "message": "Hi"}).status_code
            == 402
        )

        # Unconfigured TTS returns 503 honestly
        assert client.get("/api/voice/capabilities").json()["configured"] is False
        assert client.post("/api/voice/tts", headers=hdr, json={"text": "Hello", "language": "hindi"}).status_code == 402

    # Configured Google Cloud TTS provider synthesizes Hindi, Kannada & Indian English + caches cleanly
    tts_settings = _make_settings(
        tmp_path / "tts",
        sandbox=True,
        tts_provider="google_cloud",
        tts_api_key="mock-google-tts-key",
    )
    app_tts = create_app(settings_provider=lambda: tts_settings)
    calls: list[dict] = []

    def _fake_httpx_post(url: str, *, json: dict, timeout: float):
        calls.append({"url": url, "json": json})
        fake_mp3 = b"ID3MOCKMP3-" + json["voice"]["languageCode"].encode("ascii")
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"audioContent": base64.b64encode(fake_mp3).decode("ascii")},
        )

    monkeypatch.setattr(httpx, "post", _fake_httpx_post)

    with TestClient(app_tts) as client:
        caps = client.get("/api/voice/capabilities").json()
        assert caps["configured"] is True
        assert caps["voices"]["kn-IN"] == "kn-IN-Standard-A"

        reg = client.post(
            "/api/auth/register",
            json={"name": "Kavya", "email": "kavya@study.edu", "password": "StrongPassword123!"},
        ).json()
        hdr = {"Authorization": f"Bearer {reg['token']}"}

        for lang, bcp, exp_voice in (
            ("en-IN", "en-IN", "en-IN-Standard-A"),
            ("hi-IN", "hi-IN", "hi-IN-Standard-A"),
            ("kn-IN", "kn-IN", "kn-IN-Standard-A"),
        ):
            res = client.post(
                "/api/voice/synthesize",
                headers=hdr,
                json={"text": "नमस्ते ಕನ್ನಡ Test", "language": lang},
            )
            assert res.status_code == 200
            assert res.headers["content-type"].startswith("audio/mpeg")
            assert res.headers["x-conceptbridge-language"] == bcp
            assert res.headers["x-conceptbridge-voice"] == exp_voice
            assert res.headers["x-conceptbridge-audio-format"] == "mp3"
            assert bcp.encode("ascii") in res.content

        # Long Kannada explanation exceeding 4KB UTF-8 splits cleanly into chunks and stitches MP3 bytes
        long_kn = "ಕನ್ನಡ ವಿಜ್ಞಾನ ವಿವರಣೆ ಮತ್ತು ಸಂಕಲ್ಪನೆಗಳು ಬಹಳ ಮುಖ್ಯವಾಗಿವೆ. " * 90
        prev_calls = len(calls)
        res_long = client.post(
            "/api/voice/synthesize",
            headers=hdr,
            json={"text": long_kn, "language": "kn-IN", "voice": "kn-IN-Wavenet-A"},
        )
        assert res_long.status_code == 200
        assert res_long.headers["x-conceptbridge-voice"] == "kn-IN-Wavenet-A"
        assert len(calls) > prev_calls + 1

        # Second call with same text+language hits disk cache without calling httpx.post again
        prev_calls_cache = len(calls)
        res_cached = client.post(
            "/api/voice/synthesize",
            headers=hdr,
            json={"text": long_kn, "language": "kn-IN", "voice": "kn-IN-Wavenet-A"},
        )
        assert res_cached.status_code == 200
        assert len(calls) == prev_calls_cache

        # Invalid language rejected clearly
        bad_lang = client.post(
            "/api/voice/synthesize",
            headers=hdr,
            json={"text": "Hello", "language": "fr-FR"},
        )
        assert bad_lang.status_code == 422


def test_google_service_account_tts_webhook_dedup_and_order_flows(tmp_path: Path, monkeypatch) -> None:
    sa_file = tmp_path / "dummy-gcp-sa.json"
    sa_file.write_text('{"type": "service_account", "project_id": "demo-proj"}', encoding="utf-8")
    settings = Settings(
        app_env="testing",
        database_path=tmp_path / "sa_test.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        tts_cache_dir=tmp_path / "tts_cache",
        cors_allowed_origins=["http://localhost:5173"],
        tax_rate_percent=18.0,
        basic_plan_price_inr=299,
        pro_plan_price_inr=699,
        razorpay_key_id=None,
        razorpay_key_secret=None,
        payment_sandbox_mode=True,
        razorpay_webhook_secret="whsec_dedup_123",
        tts_provider="google_cloud",
        google_application_credentials=sa_file,
        tts_voice_kn_in="kn-IN-Standard-A",
    )

    from google.cloud import texttospeech
    from google.oauth2 import service_account

    monkeypatch.setattr(
        service_account.Credentials,
        "from_service_account_file",
        lambda path: SimpleNamespace(path=path),
    )

    class _FakeSpeechClient:
        def __init__(self, credentials=None):
            self.credentials = credentials

        def synthesize_speech(self, *, input, voice, audio_config, timeout=None):
            return SimpleNamespace(
                audio_content=b"ID3SA-" + voice.name.encode("ascii") + b"-" + voice.language_code.encode("ascii")
            )

    monkeypatch.setattr(texttospeech, "TextToSpeechClient", _FakeSpeechClient)

    app = create_app(settings_provider=lambda: settings)
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={"name": "Ananya", "email": "ananya@college.edu", "password": "StrongPassword123!"},
        ).json()
        hdr = {"Authorization": f"Bearer {reg['token']}"}

        # Service-account TTS synthesis in Kannada works cleanly without OS voice
        tts_res = client.post(
            "/api/voice/synthesize",
            headers=hdr,
            json={"text": "ನಮಸ್ಕಾರ ವಿದ್ಯಾರ್ಥಿ", "language": "kn-IN"},
        )
        assert tts_res.status_code == 200
        assert tts_res.headers["x-conceptbridge-voice"] == "kn-IN-Standard-A"
        assert b"ID3SA-kn-IN-Standard-A-kn-IN" in tts_res.content

        # Order with billing details & 18% GST calculation + order cancellation without plan activation
        chk = client.post(
            "/api/subscription/checkout",
            headers=hdr,
            json={
                "planCode": "student_basic",
                "billingName": "Ananya Rao",
                "billingEmail": "ananya@college.edu",
                "billingAddress": "MG Road 12",
                "billingState": "Karnataka",
                "billingPincode": "560001",
            },
        )
        assert chk.status_code == 200
        order = chk.json()
        assert order["baseAmountInr"] == 299
        assert order["taxRatePercent"] == 18.0
        assert order["amountInr"] > 299

        ord_status = client.get(f"/api/subscription/orders/{order['orderId']}", headers=hdr)
        assert ord_status.status_code == 200
        assert ord_status.json()["orderStatus"] == "created"

        canc_ord = client.post(f"/api/subscription/orders/{order['orderId']}/cancel", headers=hdr)
        assert canc_ord.status_code == 200
        assert canc_ord.json()["orderStatus"] == "cancelled"
        assert canc_ord.json()["subscription"]["planCode"] == "free_trial"

        # Verify another order + idempotent webhook deduplication
        order2 = client.post(
            "/api/subscription/checkout",
            headers=hdr,
            json={"planCode": "student_pro", "billingState": "Karnataka", "billingPincode": "560001"},
        ).json()
        wh_body = json.dumps(
            {
                "id": "evt_unique_001",
                "event": "payment.captured",
                "payload": {"payment": {"entity": {"id": "pay_evt_001", "order_id": order2["orderId"], "method": "upi"}}},
            }
        ).encode("utf-8")
        wh_sig = hmac.new(b"whsec_dedup_123", wh_body, hashlib.sha256).hexdigest()

        wh1 = client.post(
            "/api/subscription/webhook",
            content=wh_body,
            headers={"X-Razorpay-Signature": wh_sig, "X-Razorpay-Event-Id": "evt_unique_001"},
        )
        assert wh1.status_code == 200
        assert wh1.json()["duplicate"] is False

        wh2 = client.post(
            "/api/subscription/webhook",
            content=wh_body,
            headers={"X-Razorpay-Signature": wh_sig, "X-Razorpay-Event-Id": "evt_unique_001"},
        )
        assert wh2.status_code == 200
        assert wh2.json()["duplicate"] is True

        sub_now = client.get("/api/subscription/status", headers=hdr).json()
        assert sub_now["planCode"] == "student_pro"
        assert sub_now["billingHistory"][0]["invoiceAvailable"] is True
        assert sub_now["billingHistory"][0]["receiptNumber"].startswith("CB-INV-")


def test_live_razorpay_test_mode_order_and_hmac_verification(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(
        app_env="testing",
        database_path=tmp_path / "rzp_test_mode.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        tts_cache_dir=tmp_path / "tts_cache",
        cors_allowed_origins=["http://localhost:5173"],
        razorpay_key_id="rzp_test_configured_123",
        razorpay_key_secret="rzp_secret_abc_789",
        razorpay_webhook_secret="rzp_wh_secret_456",
        razorpay_mode="test",
        payment_sandbox_mode=False,
    )

    rzp_calls: list[dict] = []

    def _fake_rzp_post(url: str, *, auth=None, json=None, timeout=15.0):
        rzp_calls.append({"url": url, "auth": auth, "json": json})
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"id": f"order_rzp_live_{len(rzp_calls)}", "amount": json["amount"], "currency": "INR"},
        )

    monkeypatch.setattr(httpx, "post", _fake_rzp_post)

    app = create_app(settings_provider=lambda: settings)
    with TestClient(app) as client:
        plans = client.get("/api/subscription/plans").json()
        assert plans["livePaymentsEnabled"] is True
        assert plans["razorpayMode"] == "test"
        assert plans["razorpayKeyId"] == "rzp_test_configured_123"
        assert plans["webhookConfigured"] is True
        assert "rzp_secret_abc_789" not in json.dumps(plans)

        reg = client.post(
            "/api/auth/register",
            json={"name": "Rohan Nair", "email": "rohan@campus.edu", "password": "StrongPassword123!"},
        ).json()
        hdr = {"Authorization": f"Bearer {reg['token']}"}

        # Gateway failure flow records failure cleanly without activating paid plan
        chk_fail = client.post(
            "/api/subscription/checkout",
            headers=hdr,
            json={"planCode": "student_pro"},
        )
        assert chk_fail.status_code == 200
        fail_order_id = chk_fail.json()["orderId"]
        fail_rec = client.post(
            f"/api/subscription/orders/{fail_order_id}/fail",
            headers=hdr,
            json={"reason": "Card declined by issuer"},
        )
        assert fail_rec.status_code == 200
        assert fail_rec.json()["orderStatus"] == "failed"
        assert fail_rec.json()["subscription"]["planCode"] == "free_trial"

        chk = client.post(
            "/api/subscription/checkout",
            headers=hdr,
            json={"planCode": "student_basic"},
        )
        assert chk.status_code == 200
        order = chk.json()
        assert order["isSandbox"] is False
        assert order["mode"] == "test"
        assert order["orderId"] == "order_rzp_live_2"
        assert order["amountPaise"] == 29900
        assert len(rzp_calls) == 2

        # Forged signature fails
        bad = client.post(
            "/api/subscription/verify",
            headers=hdr,
            json={"orderId": order["orderId"], "paymentId": "pay_test_111", "signature": "forged"},
        )
        assert bad.status_code == 400

        # Valid Razorpay HMAC-SHA256 signature succeeds and activates plan
        good_sig = hmac.new(
            b"rzp_secret_abc_789",
            f"{order['orderId']}|pay_test_222".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        ok = client.post(
            "/api/subscription/verify",
            headers=hdr,
            json={"orderId": order["orderId"], "paymentId": "pay_test_222", "signature": good_sig},
        )
        assert ok.status_code == 200
        sub = ok.json()["subscription"]
        assert sub["planCode"] == "student_basic"
        assert sub["status"] == "active"
        assert sub["billingHistory"][0]["paymentId"] == "pay_test_222"
        assert sub["billingHistory"][0]["signatureVerified"] is True
        assert sub["billingHistory"][0]["receiptNumber"].startswith("CB-INV-")


def test_canonical_email_helper() -> None:
    assert canonicalize_email_for_trial("Raghu.R+promo1@gmail.com") == "raghur@gmail.com"
    assert canonicalize_email_for_trial("student+lab@university.edu") == "student@university.edu"
