import { useEffect, useState } from "react";
import { Check, ShoppingBag, Trash2 } from "lucide-react";
import { Cart, Preview, api } from "../api";

type Props = { token: string; revision: number; onChanged: () => void; onOrdered: () => void };

export default function CartPanel({ token, revision, onChanged, onOrdered }: Props) {
  const [cart, setCart] = useState<Cart>({ items: [], subtotal: 0, delivery_fee: 0, total: 0, currency: "INR" });
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  async function refresh() {
    try { setCart(await api.cart(token)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Cart unavailable."); }
  }
  useEffect(() => { void refresh(); }, [token, revision]);

  async function remove(dishId: string) {
    try { setCart(await api.remove(token, dishId)); setPreview(null); onChanged(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not remove item."); }
  }

  async function showPreview(reconfirmed = false) {
    setBusy(true);
    setError("");
    setSuccess("");
    try { setPreview(await api.preview(token, reconfirmed, reconfirmed ? preview?.reconfirmation_id : undefined)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not preview your order."); }
    finally { setBusy(false); }
  }

  async function placeOrder() {
    if (!preview?.confirmation_id) return;
    setBusy(true);
    setError("");
    try {
      const order = await api.placeOrder(token, preview.confirmation_id);
      setSuccess(`Order ${order.order_id} placed · ₹${order.total}`);
      setPreview(null);
      await refresh();
      onOrdered();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Order was not placed.");
    } finally { setBusy(false); }
  }

  return (
    <aside className="panel cart-panel">
      <div className="panel-heading cart-heading">
        <div><span className="eyebrow">YOUR PICKS</span><h2>Your cart <span className="cart-count">{cart.items.reduce((sum, item) => sum + item.quantity, 0)}</span></h2></div>
        <div className="bag-icon"><ShoppingBag size={18} /></div>
      </div>
      {cart.items.length === 0 ? (
        <div className="cart-empty"><div className="empty-bag"><ShoppingBag size={21} /></div><strong>Your cart is waiting</strong><p>Add something delicious and it will show up here.</p></div>
      ) : (
        <>
          {cart.items.length > 1 && <div className="cart-restaurant">{cart.items[0].restaurant_name}</div>}
          <div className="cart-lines">{cart.items.map((item) => (
            <div className="cart-line" key={item.dish_id}>
              <div className="cart-line-info"><strong>{item.name}</strong><span>₹{item.unit_price} × {item.quantity}</span></div>
              <b>₹{item.line_total}</b>
              <button type="button" aria-label={`Remove ${item.name}`} onClick={() => void remove(item.dish_id)}><Trash2 size={14} /></button>
            </div>
          ))}</div>
          <div className="cart-total"><span>Subtotal</span><b>₹{cart.subtotal}</b></div>
          <div className="cart-fee"><span>Delivery fee</span><span>₹{cart.delivery_fee}</span></div>
          <div className="cart-grand-total"><span>Total</span><strong>₹{cart.total}</strong></div>
          {!preview && <button className="button button-primary checkout-button" type="button" disabled={busy} onClick={() => void showPreview()}>{busy ? "Preparing preview..." : "Review your order"} <span>→</span></button>}
        </>
      )}
      {preview && (
        <div className="preview-box">
          <div className="preview-title"><Check size={16} /> Order preview</div>
          <p>{preview.restaurant_name} · {preview.address || "Delivery area: your profile city"}</p>
          <ul>{preview.items.map((item) => <li key={item.dish_id}>{item.quantity} × {item.name}<b>₹{item.line_total}</b></li>)}</ul>
          <div className="preview-total">Total <strong>₹{preview.total}</strong></div>
          {preview.requires_reconfirmation ? (
            <div className="budget-warning"><p>This order is above ₹2,000. Please review the total and confirm again to continue.</p><button className="button button-warning" type="button" disabled={busy} onClick={() => void showPreview(true)}><Check size={15} /> I reconfirm ₹{preview.total}</button></div>
          ) : (
            <button className="button button-primary checkout-button" type="button" disabled={busy} onClick={() => void placeOrder()}>{busy ? "Placing..." : "Confirm & place order"} <span>→</span></button>
          )}
          <button className="text-button" type="button" onClick={() => setPreview(null)}>Keep editing cart</button>
        </div>
      )}
      {error && <p className="inline-error">{error}</p>}
      {success && <p className="inline-success"><Check size={14} /> {success}</p>}
      <div className="cart-safety"><span>✦</span> Your dietary and allergen preferences are checked before every order.</div>
    </aside>
  );
}
