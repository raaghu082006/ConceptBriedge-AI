import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  CreditCard,
  Info,
  Loader2,
  Lock,
  RefreshCw,
  ShieldCheck,
  Smartphone,
} from 'lucide-react';
import { useState } from 'react';
import type {
  BillingProfile,
  CheckoutOrderPayload,
  PlansCatalog,
  SubscriptionPlan,
  SubscriptionStatus,
} from '../types/learning';
import {
  cancelCheckoutOrderApi,
  createCheckoutOrderApi,
  recordCheckoutFailureApi,
  verifyPaymentApi,
} from '../utils/apiClient';
import {
  loadRazorpayCheckoutSdk,
  type RazorpayFailurePayload,
  type RazorpayInstance,
  type RazorpayInstanceOptions,
} from '../utils/razorpayLoader';
import { BrandMark } from './BrandMark';
import type { PaymentScreenState } from './PaymentStatusView';

type PayNowState =
  | 'ready'
  | 'processing'
  | 'opening_checkout'
  | 'verifying'
  | 'success'
  | 'failed'
  | 'setup_required';

interface CheckoutPanelProps {
  plan: SubscriptionPlan;
  catalog: PlansCatalog;
  subscription: SubscriptionStatus | null | undefined;
  initialProfile?: BillingProfile;
  onBackToPlans: () => void;
  onRefreshCatalog?: () => Promise<PlansCatalog | null>;
  onSubscriptionUpdated?: (next: SubscriptionStatus) => void;
  onPaymentResult: (result: PaymentScreenState) => void;
}

export function CheckoutPanel({
  plan,
  catalog,
  subscription,
  initialProfile,
  onBackToPlans,
  onRefreshCatalog,
  onSubscriptionUpdated,
  onPaymentResult,
}: CheckoutPanelProps) {
  const [billingName, setBillingName] = useState(
    initialProfile?.name || subscription?.billingProfile?.name || ''
  );
  const [billingEmail, setBillingEmail] = useState(
    initialProfile?.email || subscription?.billingProfile?.email || ''
  );
  const [billingAddress, setBillingAddress] = useState(
    initialProfile?.address || subscription?.billingProfile?.address || ''
  );
  const [billingState, setBillingState] = useState(
    initialProfile?.state || subscription?.billingProfile?.state || ''
  );
  const [billingPincode, setBillingPincode] = useState(
    initialProfile?.pincode || subscription?.billingProfile?.pincode || ''
  );

  const gatewayReady = Boolean(catalog.livePaymentsEnabled || catalog.sandboxMode);
  const [payState, setPayState] = useState<PayNowState>(
    gatewayReady ? 'ready' : 'setup_required'
  );
  const [checkoutError, setCheckoutError] = useState('');
  const [checkingGateway, setCheckingGateway] = useState(false);
  const [sandboxOrder, setSandboxOrder] = useState<CheckoutOrderPayload | null>(null);
  const [activeOrderId, setActiveOrderId] = useState<string | null>(null);

  const paidCode = plan.code === 'student_pro' ? 'student_pro' : 'student_basic';
  const taxPercent = catalog.taxRatePercent || 0;
  const taxAmount = Number(((plan.priceInr * taxPercent) / 100).toFixed(2));
  const totalAmount = Number((plan.priceInr + taxAmount).toFixed(2));
  const nextBillingDate = new Date(Date.now() + 30 * 24 * 60 * 60 * 1000)
    .toISOString()
    .slice(0, 10);

  async function handleRecheckGateway() {
    if (!onRefreshCatalog) return;
    setCheckingGateway(true);
    setCheckoutError('');
    try {
      const latest = await onRefreshCatalog();
      if (latest && (latest.livePaymentsEnabled || latest.sandboxMode)) {
        setPayState('ready');
      } else {
        setPayState('setup_required');
      }
    } finally {
      setCheckingGateway(false);
    }
  }

  async function handleStartPayment() {
    setCheckoutError('');
    if (!gatewayReady) {
      setPayState('setup_required');
      return;
    }
    if (!billingName.trim() || !billingEmail.trim()) {
      setCheckoutError('Please confirm your billing name and registered email before proceeding.');
      return;
    }

    setPayState('processing');
    try {
      const order = await createCheckoutOrderApi({
        planCode: paidCode,
        billingName: billingName.trim(),
        billingEmail: billingEmail.trim(),
        billingAddress: billingAddress.trim(),
        billingState: billingState.trim(),
        billingPincode: billingPincode.trim(),
      });
      setActiveOrderId(order.orderId);

      if (order.isSandbox) {
        setSandboxOrder(order);
        setPayState('ready');
        return;
      }

      setPayState('opening_checkout');
      const sdkReady = await loadRazorpayCheckoutSdk();
      const w = window as unknown as {
        Razorpay?: new (opts: RazorpayInstanceOptions) => RazorpayInstance;
      };
      if (!sdkReady || typeof w.Razorpay !== 'function' || !order.keyId) {
        setPayState('failed');
        setCheckoutError(
          `Order ${order.orderId} was created, but official Razorpay Checkout SDK failed to load from checkout.razorpay.com. Check your internet connection and retry.`
        );
        return;
      }

      let resolvedOutcome = false;
      const rzp = new w.Razorpay({
        key: order.keyId,
        amount: order.amountPaise,
        currency: order.currency,
        name: 'ConceptBridge AI',
        description: `${order.planName} (${order.billingPeriod})`,
        order_id: order.orderId,
        prefill: {
          name: order.billingDetails.name,
          email: order.billingDetails.email,
        },
        notes: {
          plan_code: order.planCode,
          receipt: order.receipt,
        },
        theme: { color: '#35BFA0' },
        modal: {
          ondismiss: () => {
            if (resolvedOutcome) return;
            resolvedOutcome = true;
            void cancelCheckoutOrderApi(order.orderId)
              .catch(() => {})
              .finally(() => {
                onPaymentResult({
                  kind: 'cancelled',
                  planName: order.planName,
                });
              });
          },
        },
        handler: (resp) => {
          resolvedOutcome = true;
          setPayState('verifying');
          onPaymentResult({
            kind: 'pending',
            orderId: order.orderId,
            planCode: paidCode,
            planName: order.planName,
            amountInr: order.amountInr,
          });
          void verifyPaymentApi({
            orderId: resp.razorpay_order_id,
            paymentId: resp.razorpay_payment_id,
            signature: resp.razorpay_signature,
          })
            .then((verified) => {
              setPayState('success');
              onSubscriptionUpdated?.(verified.subscription);
              const latestTx = verified.subscription.billingHistory[0] || null;
              onPaymentResult({
                kind: 'success',
                studentName: order.billingDetails.name || 'Student',
                planName: verified.subscription.planName,
                amountInr: order.amountInr,
                currency: order.currency,
                transactionId: resp.razorpay_payment_id,
                receiptNumber: latestTx?.receiptNumber,
                subscription: verified.subscription,
                transaction: latestTx,
              });
            })
            .catch((verErr) => {
              setPayState('failed');
              onPaymentResult({
                kind: 'failed',
                planCode: paidCode,
                planName: order.planName,
                reason:
                  verErr instanceof Error
                    ? verErr.message
                    : 'Payment signature verification could not be confirmed.',
              });
            });
        },
      });

      rzp.on?.('payment.failed', (ev: RazorpayFailurePayload) => {
        if (resolvedOutcome) return;
        resolvedOutcome = true;
        setPayState('failed');
        const reasonMsg =
          ev.error?.description || 'Razorpay reported that the payment failed.';
        void recordCheckoutFailureApi(order.orderId, reasonMsg).catch(() => {});
        onPaymentResult({
          kind: 'failed',
          planCode: paidCode,
          planName: order.planName,
          reason: reasonMsg,
        });
      });

      rzp.open();
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : 'Unable to initialize payment checkout right now.';
      if (msg.toLowerCase().includes('not configured') || msg.toLowerCase().includes('setup required')) {
        setPayState('setup_required');
      } else {
        setPayState('failed');
      }
      setCheckoutError(msg);
    }
  }

  async function handleSandboxAction(action: 'succeed' | 'fail' | 'cancel') {
    if (!sandboxOrder) return;
    setCheckoutError('');
    if (action === 'cancel') {
      await cancelCheckoutOrderApi(sandboxOrder.orderId).catch(() => {});
      onPaymentResult({ kind: 'cancelled', planName: sandboxOrder.planName });
      return;
    }
    setPayState('verifying');
    try {
      const res = await verifyPaymentApi({
        orderId: sandboxOrder.orderId,
        useSandboxAutoSign: action === 'succeed',
        simulateFailureReason:
          action === 'fail' ? 'Sandbox test payment declined by user.' : undefined,
      });
      setPayState('success');
      onSubscriptionUpdated?.(res.subscription);
      const latestTx = res.subscription.billingHistory[0] || null;
      onPaymentResult({
        kind: 'success',
        studentName: billingName || 'Student',
        planName: res.subscription.planName,
        amountInr: sandboxOrder.amountInr,
        currency: sandboxOrder.currency,
        transactionId: latestTx?.paymentId || sandboxOrder.orderId,
        receiptNumber: latestTx?.receiptNumber,
        subscription: res.subscription,
        transaction: latestTx,
      });
    } catch (err) {
      setPayState('failed');
      onPaymentResult({
        kind: 'failed',
        planCode: paidCode,
        planName: sandboxOrder.planName,
        reason: err instanceof Error ? err.message : 'Sandbox payment failed.',
      });
    }
  }

  async function handleCancelCheckout() {
    if (activeOrderId) {
      await cancelCheckoutOrderApi(activeOrderId).catch(() => {});
    }
    onPaymentResult({
      kind: 'cancelled',
      planName: plan.name,
    });
  }

  const busy = payState === 'processing' || payState === 'opening_checkout' || payState === 'verifying';

  return (
    <div
      data-testid="dedicated-checkout-view"
      className="space-y-6 min-w-0 max-w-full overflow-x-hidden"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          onClick={onBackToPlans}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-300 dark:border-[#536273] bg-white dark:bg-[#20262E] text-slate-800 dark:text-[#F0F3F6] hover:border-[#35BFA0]"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Back to Plans</span>
        </button>

        <div className="inline-flex items-center gap-1.5 text-xs text-slate-600 dark:text-[#A8B5C4]">
          <Lock className="w-3.5 h-3.5 text-[#35BFA0] shrink-0" />
          <span>
            {catalog.livePaymentsEnabled
              ? `Secured by Razorpay (${catalog.razorpayMode} mode)`
              : catalog.sandboxMode
                ? 'Non-Production Sandbox Verification Mode'
                : 'Payment Setup Required'}
          </span>
        </div>
      </div>

      {!gatewayReady && (
        <div
          data-testid="payment-setup-required-banner"
          className="rounded-2xl bg-amber-500/10 border border-amber-500/35 p-5 space-y-3 text-xs text-amber-900 dark:text-amber-100"
        >
          <div className="flex items-start gap-3">
            <Info className="w-4 h-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-300" />
            <div className="space-y-1.5 min-w-0 flex-1">
              <div className="font-semibold text-sm text-slate-900 dark:text-[#F0F3F6]">
                Payment Setup Required — Configure Razorpay Credentials
              </div>
              <p className="leading-relaxed text-slate-700 dark:text-[#A3ADBA]">
                Live or Razorpay Test Mode checkout stays locked until server-side credentials are set in{' '}
                <code className="px-1 py-0.5 rounded bg-black/10 dark:bg-black/30">backend/.env</code> (ConceptBridge AI never simulates payment success or activates unpaid plans):
              </p>
              <div className="rounded-xl bg-white/80 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] p-3 font-mono text-[11px] text-slate-800 dark:text-[#A8B5C4] overflow-x-auto">
                <div>RAZORPAY_KEY_ID=rzp_test_...</div>
                <div>RAZORPAY_KEY_SECRET=...</div>
                <div>RAZORPAY_WEBHOOK_SECRET=...</div>
                <div>RAZORPAY_MODE=test</div>
              </div>
              {onRefreshCatalog && (
                <div className="pt-1">
                  <button
                    type="button"
                    disabled={checkingGateway}
                    onClick={() => void handleRecheckGateway()}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-white dark:bg-[#252D37] border border-slate-300 dark:border-[#536273] text-slate-800 dark:text-[#F0F3F6] hover:border-[#35BFA0]"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${checkingGateway ? 'animate-spin' : ''}`} />
                    <span>{checkingGateway ? 'Checking Backend...' : 'Re-check Gateway Configuration'}</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: Prefilled Billing Details + Supported Payment Methods */}
        <div className="lg:col-span-7 space-y-5 min-w-0">
          <div className="cb-steel-card rounded-2xl p-5 sm:p-6 border border-slate-200 dark:border-[#394553] space-y-4">
            <div>
              <h2 className="font-display text-base font-bold text-slate-900 dark:text-[#F0F3F6]">
                Student Billing Details
              </h2>
              <p className="text-xs text-slate-600 dark:text-[#A3ADBA] mt-0.5">
                Prefilled from your authenticated student profile. Card numbers, CVV, and UPI PINs are never collected by ConceptBridge AI — they run inside Razorpay Checkout.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-xs">
              <div className="min-w-0">
                <label className="block font-medium text-slate-700 dark:text-[#A8B5C4] mb-1">
                  Student Name *
                </label>
                <input
                  type="text"
                  value={billingName}
                  onChange={(e) => setBillingName(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
                />
              </div>
              <div className="min-w-0">
                <label className="block font-medium text-slate-700 dark:text-[#A8B5C4] mb-1">
                  Registered Email *
                </label>
                <input
                  type="email"
                  value={billingEmail}
                  onChange={(e) => setBillingEmail(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
                />
              </div>
              <div className="sm:col-span-2 min-w-0">
                <label className="block font-medium text-slate-700 dark:text-[#A8B5C4] mb-1">
                  Billing Address (Optional for tax receipt)
                </label>
                <input
                  type="text"
                  value={billingAddress}
                  onChange={(e) => setBillingAddress(e.target.value)}
                  placeholder="Street, Apartment or Campus Hostel"
                  className="w-full px-3 py-2 rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
                />
              </div>
              <div className="min-w-0">
                <label className="block font-medium text-slate-700 dark:text-[#A8B5C4] mb-1">
                  State (Optional)
                </label>
                <input
                  type="text"
                  value={billingState}
                  onChange={(e) => setBillingState(e.target.value)}
                  placeholder="e.g., Karnataka"
                  className="w-full px-3 py-2 rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
                />
              </div>
              <div className="min-w-0">
                <label className="block font-medium text-slate-700 dark:text-[#A8B5C4] mb-1">
                  PIN Code (Optional)
                </label>
                <input
                  type="text"
                  value={billingPincode}
                  onChange={(e) => setBillingPincode(e.target.value)}
                  placeholder="e.g., 560001"
                  maxLength={12}
                  className="w-full px-3 py-2 rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
                />
              </div>
            </div>
          </div>

          <div className="cb-steel-card rounded-2xl p-5 sm:p-6 border border-slate-200 dark:border-[#394553] space-y-3">
            <h3 className="font-display text-sm font-bold text-slate-900 dark:text-[#F0F3F6]">
              Official Razorpay Gateway Support
            </h3>
            {catalog.livePaymentsEnabled ? (
              <>
                <p className="text-xs text-slate-600 dark:text-[#A3ADBA]">
                  Clicking <strong>Pay Now</strong> opens the encrypted Razorpay Checkout modal supporting methods enabled on your Razorpay account:
                </p>
                {catalog.webhookConfigured === false && (
                  <div className="p-2.5 rounded-lg bg-slate-100 dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-[11px] text-slate-600 dark:text-[#A3ADBA]">
                    Direct checkout verification (<code className="font-mono">/api/subscription/verify</code>) is active. Set <code className="font-mono">RAZORPAY_WEBHOOK_SECRET</code> in <code className="font-mono">backend/.env</code> to also enable server-to-server webhook signature verification.
                  </div>
                )}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
                  {[
                    { label: 'UPI / UPI QR', icon: Smartphone },
                    { label: 'Debit / Credit Cards', icon: CreditCard },
                    { label: 'Net Banking & Wallets', icon: ShieldCheck },
                  ].map((item) => {
                    const Icon = item.icon;
                    return (
                      <div
                        key={item.label}
                        className="flex items-center gap-2 p-2.5 rounded-xl bg-slate-50 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6]"
                      >
                        <Icon className="w-4 h-4 text-[#35BFA0] shrink-0" />
                        <span>{item.label}</span>
                      </div>
                    );
                  })}
                </div>
              </>
            ) : catalog.sandboxMode ? (
              <p className="text-xs text-slate-600 dark:text-[#A3ADBA]">
                Non-production Sandbox mode is enabled. Orders are stored in SQLite and verified via server HMAC signatures without charging cards.
              </p>
            ) : (
              <p className="text-xs text-slate-600 dark:text-[#A3ADBA]">
                Supported Razorpay methods (UPI, Cards, Net Banking, Wallets) become selectable once test or live Razorpay keys are configured in <code>backend/.env</code>.
              </p>
            )}
          </div>
        </div>

        {/* Right: Order Summary & 7-State Pay Now Controller */}
        <div className="lg:col-span-5 cb-steel-card rounded-2xl p-5 sm:p-6 border border-slate-200 dark:border-[#394553] space-y-5 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-[#394553] pb-4">
            <BrandMark size={30} compact />
            <span className="text-[11px] font-mono uppercase px-2 py-0.5 rounded bg-[#35BFA0]/15 text-[#19997C] dark:text-[#35BFA0]">
              Order Summary
            </span>
          </div>

          <div className="space-y-2.5 text-xs">
            <div className="flex justify-between gap-3">
              <span className="text-slate-600 dark:text-[#A3ADBA]">Selected Plan</span>
              <span className="font-semibold text-slate-900 dark:text-[#F0F3F6] text-right">{plan.name}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-slate-600 dark:text-[#A3ADBA]">Billing Period</span>
              <span className="capitalize text-slate-900 dark:text-[#F0F3F6]">{plan.billingPeriod}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-slate-600 dark:text-[#A3ADBA]">Plan Price</span>
              <span className="font-mono text-slate-900 dark:text-[#F0F3F6]">₹{plan.priceInr.toFixed(2)}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-slate-600 dark:text-[#A3ADBA]">Applicable Taxes ({taxPercent}%)</span>
              <span className="font-mono text-slate-900 dark:text-[#F0F3F6]">₹{taxAmount.toFixed(2)}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-slate-600 dark:text-[#A3ADBA]">Next Billing Date</span>
              <span className="font-mono text-slate-900 dark:text-[#F0F3F6]">{nextBillingDate}</span>
            </div>
            <div className="flex justify-between items-baseline border-t border-slate-200 dark:border-[#394553] pt-3 gap-3">
              <span className="font-semibold text-sm text-slate-900 dark:text-[#F0F3F6]">Total Payable</span>
              <span className="font-display text-2xl font-bold text-slate-950 dark:text-[#F0F3F6]">
                ₹{totalAmount.toFixed(2)}
              </span>
            </div>
          </div>

          {checkoutError && (
            <div
              role="alert"
              className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-700 dark:text-rose-200 flex items-start gap-2 break-words"
            >
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span className="min-w-0 flex-1">{checkoutError}</span>
            </div>
          )}

          {/* Explicit Pay Now State Indicator */}
          <div className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-50 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] text-[11px]">
            <span className="text-slate-500 dark:text-[#A3ADBA]">Checkout Status</span>
            <span className="font-semibold text-slate-900 dark:text-[#F0F3F6]">
              {payState === 'ready'
                ? 'Ready to Pay'
                : payState === 'processing'
                  ? 'Processing Order...'
                  : payState === 'opening_checkout'
                    ? 'Opening Checkout...'
                    : payState === 'verifying'
                      ? 'Payment Verification...'
                      : payState === 'success'
                        ? 'Payment Successful'
                        : payState === 'failed'
                          ? 'Payment Failed'
                          : 'Payment Setup Required'}
            </span>
          </div>

          {sandboxOrder ? (
            <div className="p-4 rounded-xl bg-[#171B21] border border-[#35BFA0]/45 space-y-3 text-xs">
              <div className="font-semibold text-[#F0F3F6] break-all">
                Sandbox Order: <span className="font-mono">{sandboxOrder.orderId}</span>
              </div>
              <p className="text-[#A3ADBA] break-all">
                Amount: ₹{sandboxOrder.amountInr} · Receipt: <span className="font-mono">{sandboxOrder.receipt}</span>
              </p>
              <div className="flex flex-col gap-2">
                <button
                  type="button"
                  data-testid="sandbox-confirm-pay"
                  disabled={busy}
                  onClick={() => void handleSandboxAction('succeed')}
                  className="w-full py-2.5 rounded-xl font-semibold bg-[#35BFA0] hover:bg-[#47d1b2] text-[#171B21]"
                >
                  Verify &amp; Activate
                </button>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    data-testid="sandbox-fail-pay"
                    disabled={busy}
                    onClick={() => void handleSandboxAction('fail')}
                    className="py-2 rounded-xl font-semibold border border-rose-500/40 text-rose-400"
                  >
                    Simulate Failure
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSandboxAction('cancel')}
                    className="py-2 rounded-xl font-semibold border border-[#536273] text-[#A8B5C4]"
                  >
                    Cancel Checkout
                  </button>
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-2.5">
              <button
                type="button"
                data-testid="checkout-pay-now-btn"
                disabled={busy || payState === 'setup_required'}
                onClick={() => void handleStartPayment()}
                className="w-full inline-flex items-center justify-center gap-2 py-3 px-4 rounded-xl text-xs sm:text-sm font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21] disabled:opacity-50"
              >
                {busy ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : payState === 'success' ? (
                  <CheckCircle2 className="w-4 h-4" />
                ) : (
                  <CreditCard className="w-4 h-4" />
                )}
                <span>
                  {payState === 'processing'
                    ? 'Processing Order...'
                    : payState === 'opening_checkout'
                      ? 'Opening Checkout...'
                      : payState === 'verifying'
                        ? 'Payment Verification...'
                        : payState === 'success'
                          ? 'Payment Successful'
                          : payState === 'failed'
                            ? `Retry Payment · ₹${totalAmount.toFixed(2)}`
                            : payState === 'setup_required'
                              ? 'Payment Setup Required (Keys Missing)'
                              : `Pay Now · ₹${totalAmount.toFixed(2)}`}
                </span>
              </button>

              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={onBackToPlans}
                  className="py-2.5 px-3 rounded-xl text-xs font-medium border border-slate-300 dark:border-[#536273] text-slate-700 dark:text-[#F0F3F6]"
                >
                  Back to Plans
                </button>
                <button
                  type="button"
                  onClick={() => void handleCancelCheckout()}
                  className="py-2.5 px-3 rounded-xl text-xs font-medium border border-slate-300 dark:border-[#536273] text-slate-600 dark:text-[#A8B5C4]"
                >
                  Cancel Checkout
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
