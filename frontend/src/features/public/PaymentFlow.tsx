import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Clock3, MessageCircle, RefreshCw, ShieldCheck, Smartphone, Square, WalletCards, Zap } from 'lucide-react';
import { apiFetch } from '../../core/api/client';

type ConnectorItem = { connector_no: number; status?: string; connector_type?: string; max_power_kw?: number };
type Props = { chargerId: string; chargerName: string; whatsappNumber?: string; roamingAvailable?: boolean; connectors?: ConnectorItem[] };
type Flow = 'idle' | 'options' | 'payment' | 'success';
type PaymentMethod =
  | 'UPI'
  | 'Google Pay'
  | 'PhonePe'
  | 'Paytm'
  | 'BHIM'
  | 'Amazon Pay UPI'
  | 'CRED UPI'
  | 'Debit Card'
  | 'Credit Card'
  | 'Net Banking'
  | 'Wallet';

const ALL_PAYMENT_METHODS: PaymentMethod[] = [
  'UPI',
  'Google Pay',
  'PhonePe',
  'Paytm',
  'BHIM',
  'Amazon Pay UPI',
  'CRED UPI',
  'Debit Card',
  'Credit Card',
  'Net Banking',
  'Wallet',
];

type Order = {
  order_id: string;
  amount_inr: number;
  duration_minutes: number;
  payment_status: string;
  payment_method?: PaymentMethod;
  gateway_provider?: string;
  gateway_mode?: string;
  gateway_key_id?: string;
  checkout_ready?: boolean;
  gateway_order_id?: string;
  payment_link_url?: string;
  session_access_token?: string;
};

declare global {
  interface Window {
    Razorpay?: new (options: Record<string, unknown>) => { open: () => void };
  }
}

function loadRazorpayScript(): Promise<boolean> {
  return new Promise((resolve) => {
    if (window.Razorpay) {
      resolve(true);
      return;
    }
    const existing = document.querySelector('script[src="https://checkout.razorpay.com/v1/checkout.js"]');
    if (existing) {
      existing.addEventListener('load', () => resolve(Boolean(window.Razorpay)));
      existing.addEventListener('error', () => resolve(false));
      return;
    }
    const script = document.createElement('script');
    script.src = 'https://checkout.razorpay.com/v1/checkout.js';
    script.async = true;
    script.onload = () => resolve(Boolean(window.Razorpay));
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

type Verification = {
  session_id: string;
  session_access_token?: string;
  session_status: string;
  charging_started: boolean;
  verified_via?: string;
  message: string;
  ocpp?: { status?: string; detail?: string };
};

type LiveSession = {
  transaction_id: string;
  status: string;
  energy_kwh: number;
  duration_seconds: number;
  amount_inr: number;
  latest_power_kw?: number | null;
};

export default function PaymentFlow({ chargerId, chargerName, whatsappNumber = '', roamingAvailable = false, connectors = [] }: Props) {
  const [flow, setFlow] = useState<Flow>('idle');
  const [connectorNo, setConnectorNo] = useState<number>(connectors[0]?.connector_no || 1);
  const [mode, setMode] = useState<'amount' | 'time'>('amount');
  const [value, setValue] = useState('100');
  const [mobile, setMobile] = useState('');
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>('UPI');
  const [paymentNetwork, setPaymentNetwork] = useState<'Direct' | 'OCPI Roaming'>('Direct');
  const [roamingPartner, setRoamingPartner] = useState('');
  const [gwPaymentId, setGwPaymentId] = useState('');
  const [gwSignature, setGwSignature] = useState('');
  const [errorMsg, setErrorMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [order, setOrder] = useState<Order | null>(null);
  const [result, setResult] = useState<Verification | null>(null);
  const [liveSession, setLiveSession] = useState<LiveSession | null>(null);

  const message = useMemo(() => `I want to use charger ${chargerId}`, [chargerId]);
  const whatsappUrl = `https://wa.me/${whatsappNumber.replace(/[^0-9]/g, '')}?text=${encodeURIComponent(message)}`;

  const openWhatsApp = () => {
    window.open(whatsappNumber ? whatsappUrl : `https://wa.me/?text=${encodeURIComponent(message)}`, '_blank', 'noopener,noreferrer');
    setFlow('options');
  };

  const createOrder = async () => {
    const numeric = Number(value);
    if (!mobile.trim() || !Number.isFinite(numeric) || numeric <= 0) return;
    setBusy(true);
    setErrorMsg('');
    try {
      const created = await apiFetch<Order>('/public/payment-orders', {
        method: 'POST',
        body: JSON.stringify({
          charger_id: chargerId,
          connector_no: connectorNo,
          mobile,
          billing_mode: mode,
          value: numeric,
          payment_method: paymentMethod,
          roaming: paymentNetwork === 'OCPI Roaming',
          roaming_partner: roamingPartner,
          payment_network: paymentNetwork,
        }),
      });
      setOrder(created);
      setFlow('payment');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Could not create payment order.');
    } finally {
      setBusy(false);
    }
  };

  const verifyPayment = async (overridePaymentId?: string, overrideSignature?: string) => {
    if (!order) return;
    setBusy(true);
    setErrorMsg('');
    try {
      const verified = await apiFetch<Verification>(`/public/payment-orders/${encodeURIComponent(order.order_id)}/verify`, {
        method: 'POST',
        body: JSON.stringify({
          gateway_payment_id: (overridePaymentId ?? gwPaymentId).trim(),
          gateway_signature: (overrideSignature ?? gwSignature).trim(),
          connector_no: connectorNo,
        }),
      });
      setResult(verified);
      setFlow('success');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Payment could not be verified.');
    } finally {
      setBusy(false);
    }
  };

  const openRazorpayCheckout = async () => {
    if (!order || !order.gateway_key_id || !order.gateway_order_id) {
      setErrorMsg('Razorpay Checkout is not configured yet. Set PAYMENT_GATEWAY_KEY_ID and PAYMENT_GATEWAY_KEY_SECRET in backend .env.');
      return;
    }
    setBusy(true);
    setErrorMsg('');
    const loaded = await loadRazorpayScript();
    setBusy(false);
    if (!loaded || !window.Razorpay) {
      setErrorMsg('Could not load Razorpay Checkout script. Check your internet connection.');
      return;
    }
    const rzp = new window.Razorpay({
      key: order.gateway_key_id,
      amount: Math.round(order.amount_inr * 100),
      currency: 'INR',
      name: 'ChargerSetu',
      description: `EV Charging · ${chargerName || chargerId} (Gun ${connectorNo})`,
      order_id: order.gateway_order_id,
      prefill: { contact: mobile.replace(/[^0-9+]/g, '') },
      notes: { charger_id: chargerId, connector_no: String(connectorNo), method: paymentMethod },
      theme: { color: '#499d73' },
      handler: (response: { razorpay_payment_id?: string; razorpay_signature?: string }) => {
        const pid = response.razorpay_payment_id || '';
        const sig = response.razorpay_signature || '';
        setGwPaymentId(pid);
        setGwSignature(sig);
        void verifyPayment(pid, sig);
      },
      modal: {
        ondismiss: () => setErrorMsg('Razorpay checkout was closed before payment completed.'),
      },
    });
    rzp.open();
  };

  const refreshSession = async () => {
    const token = result?.session_access_token || order?.session_access_token;
    if (!result?.session_id || !token) return;
    try {
      const data = await apiFetch<{ session: LiveSession }>(`/public/sessions/${encodeURIComponent(result.session_id)}?token=${encodeURIComponent(token)}`);
      setLiveSession(data.session);
    } catch {
      // ignore transient errors
    }
  };

  useEffect(() => {
    if (flow !== 'success' || !result?.session_id) return;
    void refreshSession();
    const timer = window.setInterval(() => { void refreshSession(); }, 5000);
    return () => window.clearInterval(timer);
  }, [flow, result?.session_id]); // eslint-disable-line react-hooks/exhaustive-deps

  const stopSession = async () => {
    const token = result?.session_access_token || order?.session_access_token;
    if (!result?.session_id || !token) return;
    setBusy(true);
    setErrorMsg('');
    try {
      await apiFetch(`/public/sessions/${encodeURIComponent(result.session_id)}/stop?token=${encodeURIComponent(token)}`, { method: 'POST' });
      await refreshSession();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Stop request could not be confirmed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="qr-payment-flow">
      {flow === 'idle' && (
        <>
          <div className="qr-flow-head">
            <div>
              <span className="qr-flow-eyebrow">QR-FIRST CHARGING</span>
              <h2>Start charging — no app required</h2>
              <p>Continue directly in your browser or start with WhatsApp.</p>
            </div>
            <span className="qr-flow-icon"><MessageCircle size={20} /></span>
          </div>
          <button className="qr-primary" onClick={() => setFlow('options')}><Zap size={16} /> Choose Charging Option</button>
          <button className="qr-whatsapp-button" onClick={openWhatsApp}><MessageCircle size={18} /> Open WhatsApp with charger message<small>{message}</small></button>
          <div className="qr-flow-steps"><span>1. Identify charger</span><span>2. Select & pay securely</span><span>3. Track & stop live</span></div>
        </>
      )}

      {flow === 'options' && (
        <>
          <div className="qr-flow-head">
            <div><span className="qr-flow-eyebrow">SELECT CHARGING OPTION</span><h2>How would you like to pay?</h2></div>
            <span className="qr-flow-icon"><Zap size={20} /></span>
          </div>
          <div className="qr-option-grid">
            <button className={mode === 'amount' ? 'selected' : ''} onClick={() => { setMode('amount'); setValue('100'); }}><WalletCards size={19} /><b>Pay by amount</b><small>Set budget in ₹</small></button>
            <button className={mode === 'time' ? 'selected' : ''} onClick={() => { setMode('time'); setValue('30'); }}><Clock3 size={19} /><b>Pay by time</b><small>Set duration in min</small></button>
          </div>
          {connectors.length > 1 && (
            <div className="qr-payment-field">
              <span>Select connector / gun</span>
              <div className="qr-payment-network">
                {connectors.map((c) => (
                  <button
                    key={c.connector_no}
                    type="button"
                    className={connectorNo === c.connector_no ? 'selected' : ''}
                    onClick={() => setConnectorNo(c.connector_no)}
                  >
                    Gun {c.connector_no}{c.connector_type ? ` (${c.connector_type})` : ''}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="qr-payment-field">
            <span>Payment method (UPI, Cards, Net Banking &amp; Wallet)</span>
            <div className="qr-payment-network">
              {ALL_PAYMENT_METHODS.map((m) => (
                <button key={m} type="button" className={paymentMethod === m ? 'selected' : ''} onClick={() => setPaymentMethod(m)}>{m}</button>
              ))}
            </div>
          </div>
          {mode === 'amount' && (
            <div className="qr-payment-network" style={{ marginTop: '-4px' }}>
              {[50, 100, 250, 500, 1000, 2500].map((amt) => (
                <button key={amt} type="button" className={Number(value) === amt ? 'selected' : ''} onClick={() => setValue(String(amt))}>
                  ₹{amt}
                </button>
              ))}
            </div>
          )}
          {roamingAvailable && (
            <>
              <div className="qr-payment-network">
                <button className={paymentNetwork === 'Direct' ? 'selected' : ''} onClick={() => setPaymentNetwork('Direct')}>Direct</button>
                <button className={paymentNetwork === 'OCPI Roaming' ? 'selected' : ''} onClick={() => setPaymentNetwork('OCPI Roaming')}>OCPI Roaming</button>
              </div>
              {paymentNetwork === 'OCPI Roaming' && (
                <label className="qr-payment-field">Roaming partner<input placeholder="Partner party" value={roamingPartner} onChange={(e) => setRoamingPartner(e.target.value)} /></label>
              )}
            </>
          )}
          <label className="qr-payment-field">{mode === 'amount' ? 'Amount (₹)' : 'Charging time (minutes)'}<input type="number" min="1" value={value} onChange={(e) => setValue(e.target.value)} /></label>
          <label className="qr-payment-field">Customer mobile number<input type="tel" placeholder="+91 98765 43210" value={mobile} onChange={(e) => setMobile(e.target.value)} /></label>
          {errorMsg && <div className="qr-form-error">{errorMsg}</div>}
          <button className="qr-primary" disabled={busy || !mobile.trim()} onClick={() => void createOrder()}>{busy ? 'Creating order…' : 'Continue to payment'}</button>
          <button className="qr-secondary-button" onClick={() => setFlow('idle')}>Back</button>
        </>
      )}

      {flow === 'payment' && order && (
        <>
          <div className="qr-flow-head">
            <div>
              <span className="qr-flow-eyebrow">VERIFIED PAYMENT ({String(order.gateway_mode || 'sandbox').toUpperCase()})</span>
              <h2>Complete payment for {chargerName || chargerId}</h2>
            </div>
            <span className="qr-flow-icon"><ShieldCheck size={20} /></span>
          </div>
          <div className="qr-payment-summary">
            <div><span>Order ID</span><b>{order.order_id}</b></div>
            <div><span>Method</span><b>{order.payment_method || paymentMethod}</b></div>
            <div><span>Amount</span><b>₹{order.amount_inr.toFixed(2)}</b></div>
          </div>
          {paymentMethod !== 'Wallet' && order.checkout_ready && order.gateway_key_id && (
            <button className="qr-primary" disabled={busy} onClick={() => void openRazorpayCheckout()}>
              {busy ? 'Opening Razorpay…' : `Pay ₹${order.amount_inr.toFixed(2)} via Razorpay (${order.gateway_mode === 'production' ? 'Live' : 'Test'})`}
            </button>
          )}
          {paymentMethod !== 'Wallet' && !order.checkout_ready && (
            <>
              <div className="qr-payment-note" style={{ marginBottom: '8px' }}>
                <ShieldCheck size={14} /> Razorpay Checkout popup enables automatically once <code>PAYMENT_GATEWAY_KEY_ID</code> and <code>PAYMENT_GATEWAY_KEY_SECRET</code> are set in backend environment.
              </div>
              <label className="qr-payment-field">Gateway Payment ID<input value={gwPaymentId} onChange={(e) => setGwPaymentId(e.target.value)} placeholder="From gateway callback" /></label>
              <label className="qr-payment-field">Gateway HMAC Signature<input value={gwSignature} onChange={(e) => setGwSignature(e.target.value)} placeholder="Verified HMAC-SHA256 signature" /></label>
            </>
          )}
          {errorMsg && <div className="qr-form-error">{errorMsg}</div>}
          {(paymentMethod === 'Wallet' || !order.checkout_ready) && (
            <button className="qr-primary" disabled={busy} onClick={() => void verifyPayment()}>
              {busy ? 'Verifying…' : paymentMethod === 'Wallet' ? `Debit ₹${order.amount_inr.toFixed(2)} from Wallet` : `Verify & Pay ₹${order.amount_inr.toFixed(2)}`}
            </button>
          )}
          <p className="qr-payment-note"><ShieldCheck size={14} /> Unverified payments are never marked paid. Gateway webhooks also activate orders automatically.</p>
        </>
      )}

      {flow === 'success' && result && (
        <>
          <div className={`qr-payment-result ${result.charging_started ? 'started' : 'waiting'}`}>
            <CheckCircle2 size={28} />
            <span className="qr-flow-eyebrow">{liveSession?.status || result.session_status}</span>
            <h2>{liveSession?.status === 'Completed' ? 'Charging session completed' : 'Payment verified'}</h2>
            <p>{result.message}</p>
            <div className="qr-session-id"><span>Session ID</span><b>{result.session_id}</b></div>
            {liveSession && (
              <div className="qr-payment-summary" style={{ marginTop: '10px' }}>
                <div><span>Energy</span><b>{Number(liveSession.energy_kwh || 0).toFixed(3)} kWh</b></div>
                <div><span>Power</span><b>{liveSession.latest_power_kw != null ? `${liveSession.latest_power_kw} kW` : '—'}</b></div>
                <div><span>Amount</span><b>₹{Number(liveSession.amount_inr || 0).toFixed(2)}</b></div>
              </div>
            )}
            {!result.charging_started && <small><Smartphone size={13} /> OCPP: {result.ocpp?.status || 'Awaiting charger'}</small>}
          </div>
          {errorMsg && <div className="qr-form-error">{errorMsg}</div>}
          <div style={{ display: 'flex', gap: '8px', marginTop: '10px' }}>
            <button className="qr-secondary-button" onClick={() => void refreshSession()}><RefreshCw size={14} /> Refresh Status</button>
            {liveSession && ['Charging', 'Stopping'].includes(liveSession.status) && (
              <button className="qr-primary" disabled={busy} onClick={() => void stopSession()}><Square size={14} /> Stop Charging</button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
