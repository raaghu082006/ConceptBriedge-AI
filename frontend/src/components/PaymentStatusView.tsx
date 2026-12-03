import {
  AlertTriangle,
  ArrowRight,
  Ban,
  CheckCircle2,
  Clock,
  Receipt,
  RefreshCw,
} from 'lucide-react';
import { lazy, Suspense, useEffect, useState } from 'react';
import type { BillingTransaction, OrderStatusResponse, SubscriptionStatus } from '../types/learning';
import { getCheckoutOrderStatusApi } from '../utils/apiClient';
import { BrandMark } from './BrandMark';

const AuthTransition3D = lazy(() => import('./three/AuthTransition3D'));

export type PaymentScreenState =
  | {
      kind: 'success';
      studentName: string;
      planName: string;
      amountInr: number;
      currency: string;
      transactionId: string;
      receiptNumber?: string | null;
      subscription: SubscriptionStatus;
      transaction?: BillingTransaction | null;
    }
  | {
      kind: 'failed';
      planCode: 'student_basic' | 'student_pro';
      planName: string;
      reason: string;
    }
  | {
      kind: 'cancelled';
      planName: string;
    }
  | {
      kind: 'pending';
      orderId: string;
      planCode: 'student_basic' | 'student_pro';
      planName: string;
      amountInr: number;
    };

interface PaymentStatusViewProps {
  status: PaymentScreenState;
  reducedMotion?: boolean;
  onContinueDashboard?: () => void;
  onRetryCheckout: (planCode: 'student_basic' | 'student_pro') => void;
  onBackToPlans: () => void;
  onOrderResolved?: (orderRes: OrderStatusResponse) => void;
  onOpenInvoice?: (tx: BillingTransaction) => void;
}

export function PaymentStatusView({
  status,
  reducedMotion = false,
  onContinueDashboard,
  onRetryCheckout,
  onBackToPlans,
  onOrderResolved,
  onOpenInvoice,
}: PaymentStatusViewProps) {
  const [checkingPending, setCheckingPending] = useState(false);
  const [pendingNote, setPendingNote] = useState('');

  async function pollPendingOrder(orderId: string) {
    setCheckingPending(true);
    setPendingNote('');
    try {
      const res = await getCheckoutOrderStatusApi(orderId);
      if (res.verified || res.orderStatus === 'paid' || res.orderStatus === 'failed' || res.orderStatus === 'cancelled') {
        onOrderResolved?.(res);
      } else {
        setPendingNote('Backend is still awaiting authoritative confirmation from Razorpay.');
      }
    } catch (err) {
      setPendingNote(err instanceof Error ? err.message : 'Unable to check payment verification right now.');
    } finally {
      setCheckingPending(false);
    }
  }

  useEffect(() => {
    if (status.kind !== 'pending') return;
    let active = true;
    const timer = window.setInterval(() => {
      if (active) {
        void pollPendingOrder(status.orderId);
      }
    }, 4500);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [status]);

  if (status.kind === 'success') {
    return (
      <div
        data-testid="payment-status-success"
        className="relative overflow-hidden rounded-3xl border border-[#35BFA0]/45 bg-white dark:bg-[#20262E] p-7 sm:p-10 shadow-xl"
      >
        <Suspense fallback={null}>
          <AuthTransition3D reducedMotion={reducedMotion} variant="welcome" />
        </Suspense>

        <div className="relative z-10 max-w-xl mx-auto text-center space-y-5">
          <div className="flex justify-center">
            <BrandMark size={38} />
          </div>

          <div className="inline-flex items-center justify-center w-14 h-14 rounded-2xl bg-emerald-500/15 border border-emerald-500/35 text-emerald-500 mx-auto">
            <CheckCircle2 className="w-8 h-8" />
          </div>

          <div className="space-y-1.5">
            <h2 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6]">
              Payment Successful!
            </h2>
            <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA]">
              Thank you, <strong className="text-slate-900 dark:text-[#F0F3F6]">{status.studentName}</strong>. Your{' '}
              <strong className="text-[#19997C] dark:text-[#35BFA0]">{status.planName}</strong> subscription is now verified and active.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-left rounded-2xl bg-slate-50 dark:bg-[#171B21]/90 border border-slate-200 dark:border-[#394553] p-4 text-xs">
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA]">Plan Activated</div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">{status.planName}</div>
            </div>
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA]">Amount Paid</div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                ₹{status.amountInr} {status.currency}
              </div>
            </div>
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA]">Transaction Reference</div>
              <div className="font-mono text-slate-800 dark:text-[#F0F3F6] mt-0.5 break-all">
                {status.transactionId}
              </div>
            </div>
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA]">Subscription Status</div>
              <div className="font-semibold text-emerald-600 dark:text-[#35BFA0] uppercase mt-0.5">
                {status.subscription.status}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            {onContinueDashboard && (
              <button
                type="button"
                data-testid="payment-success-dashboard-btn"
                onClick={onContinueDashboard}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs sm:text-sm font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21]"
              >
                <span>Continue to Dashboard</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            )}
            {status.transaction && status.transaction.invoiceAvailable && onOpenInvoice && (
              <button
                type="button"
                onClick={() => onOpenInvoice(status.transaction!)}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-semibold border border-slate-300 dark:border-[#536273] bg-white dark:bg-[#252D37] text-slate-800 dark:text-[#F0F3F6]"
              >
                <Receipt className="w-4 h-4 text-[#35BFA0]" />
                <span>View Receipt ({status.receiptNumber})</span>
              </button>
            )}
            <button
              type="button"
              onClick={onBackToPlans}
              className="px-4 py-2.5 rounded-xl text-xs font-medium text-slate-600 dark:text-[#A3ADBA] hover:underline"
            >
              Manage Subscription
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (status.kind === 'failed') {
    return (
      <div
        data-testid="payment-status-failed"
        className="rounded-3xl border border-rose-500/40 bg-white dark:bg-[#20262E] p-7 sm:p-10 max-w-xl mx-auto text-center space-y-5"
      >
        <div className="flex justify-center">
          <BrandMark size={34} />
        </div>
        <div className="inline-flex items-center justify-center w-14 h-14 rounded-2xl bg-rose-500/15 border border-rose-500/35 text-rose-500 mx-auto">
          <AlertTriangle className="w-7 h-7" />
        </div>
        <div className="space-y-1.5">
          <h2 className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6]">
            Payment Could Not Be Completed
          </h2>
          <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA]">
            {status.reason || 'Your bank or gateway declined the transaction. No subscription upgrade was activated.'}
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
          <button
            type="button"
            onClick={() => onRetryCheckout(status.planCode)}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21]"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry Payment</span>
          </button>
          <button
            type="button"
            onClick={onBackToPlans}
            className="px-4 py-2.5 rounded-xl text-xs font-semibold border border-slate-300 dark:border-[#536273] text-slate-700 dark:text-[#F0F3F6]"
          >
            Back to Plans
          </button>
        </div>
      </div>
    );
  }

  if (status.kind === 'cancelled') {
    return (
      <div
        data-testid="payment-status-cancelled"
        className="rounded-3xl border border-slate-300 dark:border-[#394553] bg-white dark:bg-[#20262E] p-7 sm:p-10 max-w-xl mx-auto text-center space-y-5"
      >
        <div className="flex justify-center">
          <BrandMark size={34} />
        </div>
        <div className="inline-flex items-center justify-center w-14 h-14 rounded-2xl bg-slate-200 dark:bg-[#252D37] border border-slate-300 dark:border-[#536273] text-slate-600 dark:text-[#A8B5C4] mx-auto">
          <Ban className="w-7 h-7" />
        </div>
        <div className="space-y-1.5">
          <h2 className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6]">
            Checkout Cancelled
          </h2>
          <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA]">
            You closed checkout for <strong>{status.planName}</strong>. No charge was verified and your current subscription remains unchanged.
          </p>
        </div>
        <div className="pt-2">
          <button
            type="button"
            onClick={onBackToPlans}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21]"
          >
            <span>Return to Subscription Plans</span>
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      data-testid="payment-status-pending"
      className="rounded-3xl border border-[#35BFA0]/40 bg-white dark:bg-[#20262E] p-7 sm:p-10 max-w-xl mx-auto text-center space-y-5"
    >
      <div className="flex justify-center">
        <BrandMark size={34} />
      </div>
      <div className="inline-flex items-center justify-center w-14 h-14 rounded-2xl bg-[#35BFA0]/15 border border-[#35BFA0]/35 text-[#35BFA0] mx-auto">
        <Clock className="w-7 h-7 animate-pulse" />
      </div>
      <div className="space-y-1.5">
        <h2 className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6]">
          Payment Verification in Progress
        </h2>
        <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA]">
          Confirming order <span className="font-mono">{status.orderId}</span> for{' '}
          <strong>{status.planName}</strong> (₹{status.amountInr}). Access activates only after backend signature confirmation.
        </p>
        {pendingNote && (
          <p className="text-xs text-amber-600 dark:text-amber-300 pt-1">{pendingNote}</p>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
        <button
          type="button"
          disabled={checkingPending}
          onClick={() => void pollPendingOrder(status.orderId)}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21]"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${checkingPending ? 'animate-spin' : ''}`} />
          <span>{checkingPending ? 'Checking Backend...' : 'Check Verification Status'}</span>
        </button>
        <button
          type="button"
          onClick={onBackToPlans}
          className="px-4 py-2.5 rounded-xl text-xs font-semibold border border-slate-300 dark:border-[#536273] text-slate-700 dark:text-[#F0F3F6]"
        >
          Back to Plans
        </button>
      </div>
    </div>
  );
}
