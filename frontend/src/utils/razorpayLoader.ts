export interface RazorpaySuccessPayload {
  razorpay_payment_id: string;
  razorpay_order_id: string;
  razorpay_signature: string;
}

export interface RazorpayFailurePayload {
  error?: {
    code?: string;
    description?: string;
    reason?: string;
  };
}

export interface RazorpayInstanceOptions {
  key: string;
  amount: number;
  currency: string;
  name: string;
  description: string;
  order_id: string;
  prefill?: {
    name?: string;
    email?: string;
  };
  notes?: Record<string, string>;
  theme?: { color?: string };
  modal?: {
    ondismiss?: () => void;
  };
  handler: (response: RazorpaySuccessPayload) => void;
}

export interface RazorpayInstance {
  open: () => void;
  on?: (event: string, cb: (payload: RazorpayFailurePayload) => void) => void;
}

let sdkPromise: Promise<boolean> | null = null;

/**
 * Load the official Razorpay Checkout script dynamically once per browser session.
 * Never bundles secrets or collects card/UPI PIN data inside React forms.
 */
export function loadRazorpayCheckoutSdk(): Promise<boolean> {
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    return Promise.resolve(false);
  }
  const w = window as unknown as { Razorpay?: unknown };
  if (typeof w.Razorpay === 'function') {
    return Promise.resolve(true);
  }
  if (sdkPromise) return sdkPromise;

  sdkPromise = new Promise<boolean>((resolve) => {
    const script = document.createElement('script');
    script.src = 'https://checkout.razorpay.com/v1/checkout.js';
    script.async = true;
    script.onload = () => {
      resolve(typeof (window as unknown as { Razorpay?: unknown }).Razorpay === 'function');
    };
    script.onerror = () => {
      sdkPromise = null;
      resolve(false);
    };
    document.head.appendChild(script);
  });

  return sdkPromise;
}
