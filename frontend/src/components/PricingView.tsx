import {
  AlertTriangle,
  CalendarClock,
  Check,
  CreditCard,
  Info,
  Loader2,
  Receipt,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import type {
  BillingProfile,
  BillingTransaction,
  OrderStatusResponse,
  PlansCatalog,
  SubscriptionPlan,
  SubscriptionStatus,
} from '../types/learning';
import { cancelSubscriptionApi, fetchSubscriptionPlansApi } from '../utils/apiClient';
import { BillingInvoiceModal } from './BillingInvoiceModal';
import { CheckoutPanel } from './CheckoutPanel';
import { ConfirmDialog } from './ConfirmAndToast';
import { PaymentStatusView, type PaymentScreenState } from './PaymentStatusView';

interface PricingViewProps {
  subscription?: SubscriptionStatus | null;
  isAuthenticated: boolean;
  studentName?: string;
  studentEmail?: string;
  reducedMotion?: boolean;
  onSubscriptionUpdated?: (next: SubscriptionStatus) => void;
  onRequestRegister?: () => void;
  onContinueDashboard?: () => void;
}

export function PricingView({
  subscription,
  isAuthenticated,
  studentName,
  studentEmail,
  reducedMotion = false,
  onSubscriptionUpdated,
  onRequestRegister,
  onContinueDashboard,
}: PricingViewProps) {
  const [catalog, setCatalog] = useState<PlansCatalog | null>(null);
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [error, setError] = useState('');
  const [statusMessage, setStatusMessage] = useState('');
  const [checkoutPlan, setCheckoutPlan] = useState<SubscriptionPlan | null>(null);
  const [paymentStatus, setPaymentStatus] = useState<PaymentScreenState | null>(null);
  const [invoiceModalTx, setInvoiceModalTx] = useState<BillingTransaction | null>(null);
  const [historyFilter, setHistoryFilter] = useState<'verified' | 'all'>('verified');
  const [cancelDialogOpen, setCancelDialogOpen] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);

  async function reloadCatalog(): Promise<PlansCatalog | null> {
    try {
      const res = await fetchSubscriptionPlansApi();
      setCatalog(res);
      return res;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to refresh subscription catalog.');
      return null;
    }
  }

  useEffect(() => {
    let active = true;
    setLoadingCatalog(true);
    void fetchSubscriptionPlansApi()
      .then((res) => {
        if (active) setCatalog(res);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to load subscription catalog.');
        }
      })
      .finally(() => {
        if (active) setLoadingCatalog(false);
      });
    return () => {
      active = false;
    };
  }, []);

  function handleSelectPaidPlan(planCode: 'student_basic' | 'student_pro') {
    setError('');
    setStatusMessage('');
    if (!isAuthenticated) {
      onRequestRegister?.();
      return;
    }
    if (subscription?.isDemo) {
      setError('Demo workspace is isolated from billing. Sign in or register a student account to subscribe.');
      return;
    }
    const targetPlan = catalog?.plans.find((p) => p.code === planCode);
    if (targetPlan) {
      setPaymentStatus(null);
      setCheckoutPlan(targetPlan);
    }
  }

  function handleOrderResolved(orderRes: OrderStatusResponse) {
    onSubscriptionUpdated?.(orderRes.subscription);
    if (orderRes.verified && orderRes.orderStatus === 'paid') {
      const matchedTx =
        orderRes.subscription.billingHistory.find((t) => t.orderId === orderRes.orderId) || null;
      setPaymentStatus({
        kind: 'success',
        studentName: studentName || orderRes.subscription.billingProfile?.name || 'Student',
        planName: orderRes.planName,
        amountInr: orderRes.amountInr,
        currency: 'INR',
        transactionId: orderRes.paymentId || orderRes.orderId,
        receiptNumber: orderRes.receiptNumber || matchedTx?.receiptNumber,
        subscription: orderRes.subscription,
        transaction: matchedTx,
      });
    } else if (orderRes.orderStatus === 'failed') {
      setPaymentStatus({
        kind: 'failed',
        planCode: orderRes.planCode === 'student_pro' ? 'student_pro' : 'student_basic',
        planName: orderRes.planName,
        reason: orderRes.failureReason || 'Payment failed during gateway verification.',
      });
    } else if (orderRes.orderStatus === 'cancelled') {
      setPaymentStatus({
        kind: 'cancelled',
        planName: orderRes.planName,
      });
    }
  }

  async function handleConfirmCancel() {
    setIsCancelling(true);
    setError('');
    setStatusMessage('');
    try {
      const res = await cancelSubscriptionApi('User requested cancellation from Manage Subscription.');
      onSubscriptionUpdated?.(res.subscription);
      setStatusMessage(`Cancellation recorded. ${res.subscription.policyExplanation}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to cancel subscription.');
    } finally {
      setIsCancelling(false);
      setCancelDialogOpen(false);
    }
  }

  if (loadingCatalog) {
    return (
      <div className="cb-steel-card rounded-2xl p-8 flex items-center justify-center gap-2 text-xs text-slate-600 dark:text-[#A3ADBA]">
        <Loader2 className="w-4 h-4 animate-spin text-[#35BFA0]" />
        <span>Loading configurable pricing &amp; trial policy...</span>
      </div>
    );
  }

  if (paymentStatus) {
    return (
      <>
        <PaymentStatusView
          status={paymentStatus}
          reducedMotion={reducedMotion}
          onContinueDashboard={onContinueDashboard}
          onRetryCheckout={(planCode) => {
            const p = catalog?.plans.find((pl) => pl.code === planCode);
            setPaymentStatus(null);
            if (p) setCheckoutPlan(p);
          }}
          onBackToPlans={() => {
            setPaymentStatus(null);
            setCheckoutPlan(null);
          }}
          onOrderResolved={handleOrderResolved}
          onOpenInvoice={(tx) => setInvoiceModalTx(tx)}
        />
        <BillingInvoiceModal transaction={invoiceModalTx} onClose={() => setInvoiceModalTx(null)} />
      </>
    );
  }

  if (checkoutPlan && catalog) {
    const initialProfile: BillingProfile = {
      name: subscription?.billingProfile?.name || studentName || '',
      email: subscription?.billingProfile?.email || studentEmail || '',
      address: subscription?.billingProfile?.address || '',
      state: subscription?.billingProfile?.state || '',
      pincode: subscription?.billingProfile?.pincode || '',
    };
    return (
      <CheckoutPanel
        plan={checkoutPlan}
        catalog={catalog}
        subscription={subscription}
        initialProfile={initialProfile}
        onBackToPlans={() => setCheckoutPlan(null)}
        onRefreshCatalog={reloadCatalog}
        onSubscriptionUpdated={onSubscriptionUpdated}
        onPaymentResult={(res) => {
          setCheckoutPlan(null);
          setPaymentStatus(res);
        }}
      />
    );
  }

  const allHistory = subscription?.billingHistory ?? [];
  const verifiedHistory = allHistory.filter((tx) => tx.signatureVerified && tx.status === 'captured');
  const shownHistory = historyFilter === 'verified' ? verifiedHistory : allHistory;

  return (
    <div className="space-y-6" data-testid="pricing-view">
      {/* Gateway Configuration Disclosure */}
      {catalog && !catalog.livePaymentsEnabled && (
        <div className="rounded-xl bg-slate-100 dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] p-4 flex items-start gap-3 text-xs text-slate-700 dark:text-[#A8B5C4]">
          <Info className="w-4 h-4 text-[#35BFA0] shrink-0 mt-0.5" />
          <div>
            <strong className="text-slate-900 dark:text-[#F0F3F6]">
              {catalog.sandboxMode
                ? 'Razorpay Sandbox Checkout Mode Active'
                : 'Payment Setup Required for Live Upgrades'}
            </strong>
            <p className="mt-0.5 leading-relaxed">
              {catalog.sandboxMode
                ? 'Server is running in non-production Sandbox mode. Upgrade orders create backend orders and verify HMAC-SHA256 signatures without charging live cards.'
                : 'New accounts still activate a full 15-day free trial. Live Razorpay upgrades will activate once RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, and RAZORPAY_WEBHOOK_SECRET are configured in backend/.env.'}
            </p>
          </div>
        </div>
      )}

      {/* Manage Current Subscription / Trial Card */}
      {isAuthenticated && subscription && (
        <section
          data-testid="subscription-status-card"
          className="cb-steel-card rounded-2xl p-5 sm:p-6 border border-slate-200 dark:border-[#394553] space-y-4"
        >
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A3ADBA]">
                  Manage Subscription
                </span>
                <span
                  className={`px-2 py-0.5 rounded-md text-[11px] font-mono font-semibold uppercase ${
                    subscription.status === 'active'
                      ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/35'
                      : subscription.status === 'trialing'
                        ? 'bg-[#35BFA0]/15 text-[#19997C] dark:text-[#35BFA0] border border-[#35BFA0]/35'
                        : subscription.status === 'demo'
                          ? 'bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-500/35'
                          : 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-500/35'
                  }`}
                >
                  {subscription.status}
                </span>
              </div>
              <h2 className="font-display text-lg font-bold text-slate-900 dark:text-[#F0F3F6]">
                {subscription.planName}
              </h2>
              <p className="text-xs text-slate-600 dark:text-[#A3ADBA]">
                {subscription.isTrial
                  ? `${subscription.trialDaysRemaining} day(s) remaining · Trial expires ${subscription.trialExpiresAt?.slice(0, 10) || ''}`
                  : subscription.currentPeriodEnd
                    ? `Active period ends ${subscription.currentPeriodEnd.slice(0, 10)}${subscription.cancelAtPeriodEnd ? ' (Cancellation scheduled)' : ''}`
                    : subscription.policyExplanation}
              </p>
            </div>

            {!subscription.isDemo &&
              subscription.status !== 'expired' &&
              !(subscription.status === 'cancelled' && !subscription.hasAccess) &&
              !subscription.cancelAtPeriodEnd && (
                <button
                  type="button"
                  data-testid="cancel-subscription-button"
                  onClick={() => setCancelDialogOpen(true)}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold border border-rose-500/40 text-rose-600 dark:text-rose-400 bg-rose-500/10 hover:bg-rose-500/20 shrink-0 self-start lg:self-center"
                >
                  <XCircle className="w-3.5 h-3.5" />
                  <span>Cancel Subscription</span>
                </button>
              )}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-3 border-t border-slate-200 dark:border-[#394553] text-xs">
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA] flex items-center gap-1">
                <CalendarClock className="w-3.5 h-3.5" /> Start Date
              </div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                {(subscription.currentPeriodStart || subscription.trialStartedAt || '').slice(0, 10) || '—'}
              </div>
            </div>
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA]">
                {subscription.isTrial ? 'Trial Expiry Date' : 'Next Billing Date'}
              </div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                {(subscription.currentPeriodEnd || subscription.trialExpiresAt || '').slice(0, 10) || '—'}
              </div>
            </div>
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA]">Renewal Amount</div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                {subscription.renewalAmountInr > 0 ? `₹${subscription.renewalAmountInr} / month` : 'No automatic renewal'}
              </div>
            </div>
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA]">Cancellation Policy</div>
              <div className="font-medium text-slate-800 dark:text-[#A8B5C4] mt-0.5 capitalize">
                {subscription.cancellationPolicy.replace('_', ' ')}
              </div>
            </div>
          </div>
        </section>
      )}

      {error && (
        <div
          role="alert"
          data-testid="pricing-error-banner"
          className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-700 dark:text-rose-200 flex items-start gap-2"
        >
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {statusMessage && (
        <div
          role="status"
          data-testid="pricing-status-banner"
          className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/35 text-xs text-emerald-700 dark:text-emerald-200 flex items-start gap-2"
        >
          <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{statusMessage}</span>
        </div>
      )}

      {/* Plan Comparison Grid */}
      {catalog && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {catalog.plans.map((plan) => {
            const isCurrent =
              isAuthenticated && subscription && subscription.planCode === plan.code && subscription.hasAccess;
            const isTrialPlan = plan.code === 'free_trial';
            const paidPlanCode =
              plan.code === 'student_basic' || plan.code === 'student_pro' ? plan.code : null;

            return (
              <div
                key={plan.code}
                data-testid={`plan-card-${plan.code}`}
                className={`cb-steel-card rounded-2xl p-6 border flex flex-col justify-between gap-5 ${
                  plan.popular
                    ? 'border-[#35BFA0] ring-1 ring-[#35BFA0]/40'
                    : 'border-slate-200 dark:border-[#394553]'
                }`}
              >
                <div className="space-y-4">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="font-display text-lg font-bold text-slate-900 dark:text-[#F0F3F6]">
                        {plan.name}
                      </h3>
                      <p className="text-xs text-slate-600 dark:text-[#A3ADBA] mt-1">{plan.tagline}</p>
                    </div>
                    {plan.popular && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-semibold bg-[#35BFA0]/15 text-[#19997C] dark:text-[#35BFA0] border border-[#35BFA0]/35 shrink-0">
                        <Sparkles className="w-3 h-3" /> Popular
                      </span>
                    )}
                  </div>

                  <div className="flex items-baseline gap-1.5 border-y border-slate-200 dark:border-[#394553] py-3">
                    <span className="font-display text-3xl font-bold text-slate-950 dark:text-[#F0F3F6]">
                      {plan.priceInr === 0 ? 'Free' : `₹${plan.priceInr}`}
                    </span>
                    <span className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                      / {plan.billingPeriod}
                    </span>
                  </div>

                  <ul className="space-y-2 text-xs text-slate-700 dark:text-[#F0F3F6]">
                    {plan.features.map((feat) => (
                      <li key={feat} className="flex items-start gap-2">
                        <Check className="w-4 h-4 text-[#35BFA0] shrink-0 mt-0.5" />
                        <span>{feat}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                {isCurrent ? (
                  <div className="w-full py-2.5 text-center rounded-xl text-xs font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/35">
                    Current Active Plan
                  </div>
                ) : isTrialPlan ? (
                  isAuthenticated ? (
                    <div className="w-full py-2.5 text-center rounded-xl text-xs font-medium bg-slate-100 dark:bg-[#20262E] text-slate-600 dark:text-[#A3ADBA] border border-slate-200 dark:border-[#394553]">
                      {subscription?.trialEligible ? 'Eligible for Trial' : '1 Trial per student email'}
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onRequestRegister?.()}
                      className="w-full py-2.5 px-4 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#536273] dark:hover:bg-[#647589] text-white"
                    >
                      Start {catalog.trialDays}-Day Free Trial
                    </button>
                  )
                ) : paidPlanCode ? (
                  <button
                    type="button"
                    data-testid={`upgrade-btn-${paidPlanCode}`}
                    onClick={() => handleSelectPaidPlan(paidPlanCode)}
                    className={`w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl text-xs font-semibold transition-all ${
                      plan.popular
                        ? 'bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21]'
                        : 'bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#536273] text-slate-900 dark:text-[#F0F3F6] hover:border-[#35BFA0]'
                    }`}
                  >
                    <CreditCard className="w-3.5 h-3.5" />
                    <span>
                      {isAuthenticated
                        ? subscription?.planCode === 'student_pro' && paidPlanCode === 'student_basic'
                          ? `Switch to ${plan.name}`
                          : `Choose ${plan.name}`
                        : `Register & Choose ${plan.name}`}
                    </span>
                  </button>
                ) : null}
              </div>
            );
          })}
        </div>
      )}

      {/* Verified Billing History & Invoices */}
      {isAuthenticated && subscription && allHistory.length > 0 && (
        <section
          data-testid="billing-history-section"
          className="cb-steel-card rounded-2xl p-5 sm:p-6 border border-slate-200 dark:border-[#394553] space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Receipt className="w-4 h-4 text-[#35BFA0]" />
              <h3 className="font-display text-sm font-semibold text-slate-900 dark:text-[#F0F3F6]">
                Payment History &amp; Receipts
              </h3>
            </div>
            <div className="flex items-center gap-1.5 text-xs">
              <button
                type="button"
                onClick={() => setHistoryFilter('verified')}
                className={`px-2.5 py-1 rounded-lg font-medium ${
                  historyFilter === 'verified'
                    ? 'bg-slate-900 text-white dark:bg-[#35BFA0] dark:text-[#171B21]'
                    : 'bg-slate-100 dark:bg-[#20262E] text-slate-600 dark:text-[#A3ADBA]'
                }`}
              >
                Verified ({verifiedHistory.length})
              </button>
              <button
                type="button"
                onClick={() => setHistoryFilter('all')}
                className={`px-2.5 py-1 rounded-lg font-medium ${
                  historyFilter === 'all'
                    ? 'bg-slate-900 text-white dark:bg-[#35BFA0] dark:text-[#171B21]'
                    : 'bg-slate-100 dark:bg-[#20262E] text-slate-600 dark:text-[#A3ADBA]'
                }`}
              >
                All Attempts ({allHistory.length})
              </button>
            </div>
          </div>

          {shownHistory.length === 0 ? (
            <div className="text-xs text-slate-500 dark:text-[#A3ADBA] py-3">
              No verified payment captures recorded yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-[#394553] text-slate-500 dark:text-[#A3ADBA]">
                    <th className="py-2 pr-3">Payment Date</th>
                    <th className="py-2 pr-3">Plan</th>
                    <th className="py-2 pr-3">Amount</th>
                    <th className="py-2 pr-3">Transaction ID</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2">Invoice / Receipt</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-[#394553]/60">
                  {shownHistory.map((tx) => (
                    <tr key={tx.id}>
                      <td className="py-2.5 pr-3 text-slate-600 dark:text-[#A3ADBA]">
                        {tx.createdAt.slice(0, 10)}
                      </td>
                      <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-[#F0F3F6]">
                        {tx.planName}
                      </td>
                      <td className="py-2.5 pr-3 font-semibold text-slate-900 dark:text-[#F0F3F6]">
                        ₹{tx.amountInr} {tx.currency}
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-slate-800 dark:text-[#F0F3F6]">
                        {tx.paymentId}
                      </td>
                      <td className="py-2.5 pr-3 uppercase font-mono text-[11px]">{tx.status}</td>
                      <td className="py-2.5">
                        {tx.invoiceAvailable ? (
                          <button
                            type="button"
                            onClick={() => setInvoiceModalTx(tx)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold bg-[#35BFA0]/15 text-[#19997C] dark:text-[#35BFA0] border border-[#35BFA0]/35"
                          >
                            <Receipt className="w-3 h-3" />
                            <span>{tx.receiptNumber}</span>
                          </button>
                        ) : (
                          <span className="text-slate-500 dark:text-[#7D8B99]">
                            {tx.failureReason || 'Unverified'}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <BillingInvoiceModal transaction={invoiceModalTx} onClose={() => setInvoiceModalTx(null)} />

      <ConfirmDialog
        isOpen={cancelDialogOpen}
        title="Cancel your ConceptBridge AI subscription?"
        description={
          subscription?.policyExplanation ||
          'Confirming will stop automatic renewal while preserving all of your subjects, notes, and learning progress.'
        }
        confirmLabel={isCancelling ? 'Cancelling...' : 'Confirm Cancellation'}
        tone="danger"
        onConfirm={() => void handleConfirmCancel()}
        onCancel={() => setCancelDialogOpen(false)}
      />
    </div>
  );
}
