import { Printer, ShieldCheck, X } from 'lucide-react';
import type { BillingTransaction } from '../types/learning';
import { BrandMark } from './BrandMark';

interface BillingInvoiceModalProps {
  transaction: BillingTransaction | null;
  onClose: () => void;
}

export function BillingInvoiceModal({ transaction, onClose }: BillingInvoiceModalProps) {
  if (!transaction || !transaction.invoiceAvailable) return null;

  const baseInr = Number((transaction.amountInr - (transaction.taxInr || 0)).toFixed(2));

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Verified Payment Receipt"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#0d1014]/80 p-4 backdrop-blur-xs"
    >
      <div className="cb-steel-card w-full max-w-lg rounded-2xl border border-slate-200 dark:border-[#394553] overflow-hidden shadow-2xl">
        <div className="px-6 py-4 border-b border-slate-200 dark:border-[#394553] bg-slate-50 dark:bg-[#20262E] flex items-center justify-between gap-3">
          <BrandMark size={30} compact />
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21]"
            >
              <Printer className="w-3.5 h-3.5" />
              <span>Print Receipt</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close receipt"
              className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 dark:text-[#A3ADBA] dark:hover:text-[#F0F3F6]"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="p-6 space-y-5 text-xs">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="text-[11px] uppercase tracking-wider text-slate-500 dark:text-[#A3ADBA]">
                Verified Tax Receipt
              </div>
              <div className="font-mono text-sm font-bold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                {transaction.receiptNumber}
              </div>
            </div>
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-[#35BFA0] border border-emerald-500/30 font-semibold">
              <ShieldCheck className="w-3.5 h-3.5" />
              Verified Capture
            </span>
          </div>

          <div className="grid grid-cols-2 gap-3 p-3.5 rounded-xl bg-slate-50 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553]">
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA]">Billed To</div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                {transaction.billingName || 'Student Subscriber'}
              </div>
              {transaction.billingEmail && (
                <div className="text-slate-600 dark:text-[#A3ADBA]">{transaction.billingEmail}</div>
              )}
              {(transaction.billingAddress || transaction.billingState || transaction.billingPincode) && (
                <div className="text-slate-500 dark:text-[#7D8B99] mt-0.5">
                  {[transaction.billingAddress, transaction.billingState, transaction.billingPincode]
                    .filter(Boolean)
                    .join(', ')}
                </div>
              )}
            </div>
            <div>
              <div className="text-slate-500 dark:text-[#A3ADBA]">Transaction Details</div>
              <div className="font-mono text-slate-800 dark:text-[#F0F3F6] mt-0.5 break-all">
                Pay ID: {transaction.paymentId}
              </div>
              <div className="font-mono text-slate-600 dark:text-[#A3ADBA] break-all">
                Order: {transaction.orderId}
              </div>
              <div className="text-slate-500 dark:text-[#A3ADBA] mt-0.5">
                Date: {transaction.createdAt.slice(0, 10)} · {transaction.method}
              </div>
            </div>
          </div>

          <div className="border-t border-slate-200 dark:border-[#394553] pt-3 space-y-2">
            <div className="flex justify-between text-slate-700 dark:text-[#F0F3F6]">
              <span>{transaction.planName} (Monthly Access)</span>
              <span className="font-mono">₹{baseInr.toFixed(2)}</span>
            </div>
            {transaction.taxInr > 0 && (
              <div className="flex justify-between text-slate-600 dark:text-[#A3ADBA]">
                <span>Applicable Taxes</span>
                <span className="font-mono">₹{transaction.taxInr.toFixed(2)}</span>
              </div>
            )}
            <div className="flex justify-between font-bold text-sm text-slate-950 dark:text-[#F0F3F6] border-t border-slate-200 dark:border-[#394553] pt-2">
              <span>Total Paid ({transaction.currency})</span>
              <span className="font-mono">₹{transaction.amountInr.toFixed(2)}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
