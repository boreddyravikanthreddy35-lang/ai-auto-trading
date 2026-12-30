const scriptPromises = {};

function loadExternalScript(src) {
  if (scriptPromises[src]) return scriptPromises[src];
  scriptPromises[src] = new Promise((resolve) => {
    const existing = document.querySelector(`script[src="${src}"]`);
    if (existing) return resolve(true);
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.onload = () => resolve(true);
    script.onerror = () => {
      delete scriptPromises[src];
      resolve(false);
    };
    document.body.appendChild(script);
  });
  return scriptPromises[src];
}

export async function openRazorpayCheckout(
  orderData,
  { name, email, description, onVerify, onDismiss, onError }
) {
  const loaded = await loadExternalScript("https://checkout.razorpay.com/v1/checkout.js");
  if (!loaded || !window.Razorpay) {
    onError?.("Failed to load Razorpay Checkout SDK. Check network/ad-blocker.");
    return;
  }

  const options = {
    key: orderData.key_id,
    amount: orderData.amount,
    currency: orderData.currency || "INR",
    name: "SignalForge",
    description: description || "SignalForge Payment",
    order_id: orderData.order_id,
    handler: async function (response) {
      if (!response?.razorpay_payment_id || !response?.razorpay_signature) {
        onError?.("Razorpay did not return a cryptographic payment signature.");
        return;
      }
      await onVerify?.({
        razorpay_order_id: response.razorpay_order_id || orderData.order_id,
        razorpay_payment_id: response.razorpay_payment_id,
        razorpay_signature: response.razorpay_signature,
      });
    },
    modal: {
      ondismiss: () => onDismiss?.(),
    },
    prefill: {
      name: name || "Trader",
      email: email || "",
    },
    theme: { color: "#06b6d4" },
  };

  try {
    const rzp = new window.Razorpay(options);
    rzp.on("payment.failed", (resp) => {
      onError?.(resp?.error?.description || "Razorpay payment failed");
    });
    rzp.open();
  } catch (e) {
    onError?.(e?.message || "Unable to open Razorpay Checkout");
  }
}

export async function openCashfreeCheckout(orderData, { onComplete, onError }) {
  const loaded = await loadExternalScript("https://sdk.cashfree.com/js/v3/cashfree.js");
  if (!loaded || typeof window.Cashfree !== "function") {
    onError?.("Failed to load Cashfree Checkout SDK. Check network/ad-blocker.");
    return;
  }

  try {
    const mode = orderData.cashfree_env === "production" ? "production" : "sandbox";
    const cashfree = window.Cashfree({ mode });
    const result = await cashfree.checkout({
      paymentSessionId: orderData.payment_session_id,
      redirectTarget: "_modal",
    });
    if (result?.error) {
      onError?.(result.error.message || "Cashfree checkout failed or cancelled");
      return;
    }
    await onComplete?.(orderData.order_id);
  } catch (e) {
    onError?.(e?.message || "Unable to open Cashfree Checkout");
  }
}
