import { FormEvent, useEffect, useState } from "react";
import { ArrowRight, Bell, ChefHat, CircleUserRound, Compass, LogOut, MessageCircle, PackageCheck, Settings2, Sparkles } from "lucide-react";
import { Order, Profile, api } from "./api";
import CartPanel from "./components/CartPanel";
import ChatPanel from "./components/ChatPanel";
import ProfilePanel from "./components/ProfilePanel";
import RestaurantDiscovery from "./components/RestaurantDiscovery";

type Page = "chat" | "discover" | "orders" | "profile";
const BASE_PROFILE: Profile = { diet: "veg", allergens: [], city: "Bengaluru", budget: 500 };

export default function App() {
  const [token, setToken] = useState(localStorage.getItem("twiggy_token") || "");
  const [profile, setProfile] = useState<Profile>(BASE_PROFILE);
  const [page, setPage] = useState<Page>("chat");
  const [cartRevision, setCartRevision] = useState(0);
  const [orders, setOrders] = useState<Order[]>([]);
  const [authMode, setAuthMode] = useState<"login" | "register" | "eval">("eval");
  const [authForm, setAuthForm] = useState({ email: "", password: "", diet: "veg" as Profile["diet"], allergens: "", city: "Bengaluru", budget: 500 });
  const [authError, setAuthError] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [orderBusy, setOrderBusy] = useState(false);

  useEffect(() => {
    if (!token) return;
    api.profile(token).then(setProfile).catch(() => {
      localStorage.removeItem("twiggy_token");
      setToken("");
    });
  }, [token]);

  async function authenticate(event: FormEvent) {
    event.preventDefault();
    setAuthBusy(true); setAuthError("");
    const data: Profile = { diet: authForm.diet, allergens: authForm.allergens.split(",").map((item) => item.trim()).filter(Boolean), city: authForm.city, budget: authForm.budget };
    try {
      const result = authMode === "login"
        ? await api.login(authForm.email, authForm.password)
        : authMode === "register"
          ? await api.register({ ...data, email: authForm.email, password: authForm.password })
          : { token: (await api.evalToken(data)).token, profile: data };
      localStorage.setItem("twiggy_token", result.token);
      setProfile(result.profile);
      setToken(result.token);
    } catch (reason) {
      setAuthError(reason instanceof Error ? reason.message : "Could not sign in.");
    } finally { setAuthBusy(false); }
  }

  function signOut() {
    localStorage.removeItem("twiggy_token");
    setToken("");
    setProfile(BASE_PROFILE);
  }

  async function loadOrders() {
    if (!token) return;
    try { setOrders(await api.orders(token)); }
    catch (reason) { setNotice(reason instanceof Error ? reason.message : "Could not load your orders."); }
  }
  useEffect(() => { if (page === "orders") void loadOrders(); }, [page, token]);

  async function advanceOrders() {
    setOrderBusy(true);
    try {
      const result = await api.advanceOrders(token);
      setNotice(result.advanced_orders ? `${result.advanced_orders} order status${result.advanced_orders === 1 ? "" : "es"} advanced.` : "No active orders to advance.");
      await loadOrders();
    } catch (reason) { setNotice(reason instanceof Error ? reason.message : "Simulator failed."); }
    finally { setOrderBusy(false); }
  }

  if (!token) {
    return (
      <main className="auth-page">
        <div className="auth-visual"><div className="auth-brand"><span className="brand-mark"><ChefHat size={20} /></span> twiggy <b>genie</b></div>
          <div className="auth-copy"><span className="eyebrow">YOUR VERY OWN FOOD GENIE</span><h1>Good food.<br /><em>Good instincts.</em></h1><p>Tell Genie what you love, what to avoid, and what you're craving. We'll take it from there — thoughtfully.</p>
            <div className="auth-perks"><span>✦ Your preferences, remembered</span><span>✦ Every order, checked for you</span><span>✦ You always make the final call</span></div>
          </div><div className="auth-food-art"><span>🍜</span><span>🥗</span><span>🥟</span><span>🍛</span></div>
          <small className="auth-footnote">Made for your cravings. Built around your choices.</small>
        </div>
        <section className="auth-card">
          <div className="auth-mobile-brand"><span className="brand-mark"><ChefHat size={19} /></span> twiggy <b>genie</b></div>
          <span className="eyebrow">{authMode === "login" ? "WELCOME BACK" : authMode === "register" ? "MAKE YOURSELF AT HOME" : "TRY A PERSONALIZED SESSION"}</span>
          <h2>{authMode === "login" ? "Good to see you again." : authMode === "register" ? "Your next favorite starts here." : "Let's make this yours."}</h2>
          <p className="auth-subtitle">{authMode === "login" ? "Sign in to pick up where you left off." : authMode === "register" ? "Create an account and tell Genie what you love." : "Start with a fresh evaluation profile, no account needed."}</p>
          <form onSubmit={authenticate} className="auth-form">
            {authMode !== "login" && <>
              {authMode === "register" && <label>Email address<input required type="email" autoComplete="email" value={authForm.email} onChange={(e) => setAuthForm({ ...authForm, email: e.target.value })} placeholder="you@example.com" /></label>}
              <div className="two-fields"><label>Diet<select value={authForm.diet} onChange={(e) => setAuthForm({ ...authForm, diet: e.target.value as Profile["diet"] })}><option value="veg">Vegetarian</option><option value="nonveg">Non-vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option></select></label>
                <label>City<select value={authForm.city} onChange={(e) => setAuthForm({ ...authForm, city: e.target.value })}>{["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"].map((city) => <option key={city}>{city}</option>)}</select></label></div>
              <label>Allergens to avoid<input value={authForm.allergens} onChange={(e) => setAuthForm({ ...authForm, allergens: e.target.value })} placeholder="e.g. peanuts, dairy" /></label>
              <label>Default budget<input type="number" min={1} max={100000} value={authForm.budget} onChange={(e) => setAuthForm({ ...authForm, budget: Number(e.target.value) })} /></label>
            </>}
            {authMode !== "eval" && <>
              <label>Email address<input required type="email" autoComplete="email" value={authForm.email} onChange={(e) => setAuthForm({ ...authForm, email: e.target.value })} placeholder="you@example.com" /></label>
              <label>Password<input required type="password" minLength={authMode === "register" ? 10 : 1} autoComplete={authMode === "login" ? "current-password" : "new-password"} value={authForm.password} onChange={(e) => setAuthForm({ ...authForm, password: e.target.value })} placeholder={authMode === "register" ? "At least 10 characters" : "Your password"} /></label>
            </>}
            {authError && <p className="inline-error">{authError}</p>}
            <button type="submit" className="button button-primary auth-submit" disabled={authBusy}>{authBusy ? "One moment..." : authMode === "login" ? "Sign in" : authMode === "register" ? "Create account" : "Start Genie"} <ArrowRight size={16} /></button>
          </form>
          <div className="auth-links">
            <button type="button" onClick={() => { setAuthMode(authMode === "login" ? "eval" : "login"); setAuthError(""); }}>{authMode === "login" ? "Start a new session" : "Already have an account? Sign in"}</button>
            <button type="button" onClick={() => { setAuthMode(authMode === "register" ? "eval" : "register"); setAuthError(""); }}>{authMode === "register" ? "Use a quick session instead" : "Create an account"}</button>
          </div>
          <div className="auth-security"><span>🔒</span> Your order is never placed without your confirmation.</div>
        </section>
      </main>
    );
  }

  const pageTitles: Record<Page, { eyebrow: string; title: string; subtitle: string }> = {
    chat: { eyebrow: "YOUR PERSONAL FOOD ASSISTANT", title: "A little help with your cravings.", subtitle: "Tell Genie what you're in the mood for." },
    discover: { eyebrow: "GOOD FOOD AROUND YOU", title: "Find your next favourite.", subtitle: "Every pick is filtered around your profile." },
    orders: { eyebrow: "THE GOOD THINGS YOU ORDERED", title: "Your orders.", subtitle: "Follow along from kitchen to doorstep." },
    profile: { eyebrow: "MADE JUST FOR YOU", title: "Your little food profile.", subtitle: "Keep your preferences and delivery details up to date." }
  };
  const current = pageTitles[page];

  return (
    <div className="app-shell">
      <header className="topbar">
        <button className="wordmark" type="button" onClick={() => setPage("chat")}><span className="brand-mark"><ChefHat size={18} /></span><span>twiggy <b>genie</b></span></button>
        <div className="topbar-location"><span className="location-dot" /><span>Delivering around</span><strong>{profile.city}</strong><span>⌄</span></div>
        <div className="topbar-actions"><button className="icon-button notification-button" aria-label="Notifications"><Bell size={18} /><i /></button>
          <button className="user-chip" type="button" onClick={() => setPage("profile")}><span>{profile.email?.slice(0, 1).toUpperCase() || "G"}</span><b>{profile.email?.split("@")[0] || "Guest"}</b><CircleUserRound size={16} /></button>
        </div>
      </header>
      <div className="dashboard-body">
        <nav className="sidebar">
          <span className="nav-caption">YOUR SPACE</span>
          <button className={page === "chat" ? "active" : ""} onClick={() => setPage("chat")}><MessageCircle size={18} /> Genie chat</button>
          <button className={page === "discover" ? "active" : ""} onClick={() => setPage("discover")}><Compass size={18} /> Discover</button>
          <button className={page === "orders" ? "active" : ""} onClick={() => setPage("orders")}><PackageCheck size={18} /> Your orders{orders.some((order) => order.status !== "DELIVERED") && <i className="nav-order-dot" />}</button>
          <button className={page === "profile" ? "active" : ""} onClick={() => setPage("profile")}><Settings2 size={18} /> Preferences</button>
          <div className="sidebar-note"><div><Sparkles size={16} /></div><strong>A note from Genie</strong><p>Your food preferences are checked before a dish can make it into your cart.</p></div>
          <button className="sidebar-signout" onClick={signOut}><LogOut size={16} /> Sign out</button>
        </nav>
        <main className="main-content">
          <div className="page-intro"><div><span className="eyebrow">{current.eyebrow}</span><h1>{current.title}</h1><p>{current.subtitle}</p></div><div className="today-pill"><span>✦</span> Made around you</div></div>
          {notice && <button className="notice-banner" onClick={() => setNotice("")}>{notice} <span>×</span></button>}
          <div className={`content-grid ${page !== "chat" ? "hidden" : ""}`}><ChatPanel token={token} onCartChanged={() => setCartRevision((n) => n + 1)} /><CartPanel token={token} revision={cartRevision} onChanged={() => setCartRevision((n) => n + 1)} onOrdered={() => { setCartRevision((n) => n + 1); void loadOrders(); setPage("orders"); }} /></div>
          {page === "discover" && <div className="content-grid"><RestaurantDiscovery token={token} city={profile.city} onAdded={() => setCartRevision((n) => n + 1)} /><CartPanel token={token} revision={cartRevision} onChanged={() => setCartRevision((n) => n + 1)} onOrdered={() => { setCartRevision((n) => n + 1); void loadOrders(); setPage("orders"); }} /></div>}
          {page === "profile" && <ProfilePanel token={token} profile={profile} onSaved={setProfile} />}
          {page === "orders" && <section className="panel orders-panel">
            <div className="orders-toolbar"><div><span className="eyebrow">A LITTLE UPDATE</span><h2>Order tracking</h2></div><button className="button button-outline" onClick={() => void advanceOrders()} disabled={orderBusy}>{orderBusy ? "Updating..." : "Advance simulator"} <ArrowRight size={15} /></button></div>
            <p className="simulator-note">The simulator advances each of your active orders by one real lifecycle step.</p>
            {orders.length === 0 ? <div className="empty-state"><span>🛵</span><h3>No orders just yet</h3><p>When you're ready, Genie can help you find something lovely.</p><button className="button button-outline" onClick={() => setPage("discover")}>Explore food</button></div> :
              <div className="order-list">{orders.map((order) => {
                const states = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
                const currentStep = states.indexOf(order.status);
                return <article className="order-card" key={order.order_id}>
                  <div className="order-card-heading"><div><span className="order-id">ORDER · {order.order_id.slice(0, 8).toUpperCase()}</span><strong>{order.status.replace(/_/g, " ")}</strong></div><span className={`status-tag status-${order.status.toLowerCase()}`}>{order.status.replace(/_/g, " ")}</span></div>
                  <div className="order-items-summary">{order.items.map((item) => <span key={item.name}>{item.quantity} × {item.name}</span>)}</div>
                  <div className="order-progress">{states.map((state, index) => <div key={state} className={index <= currentStep ? "complete" : ""}><i />{state.replace(/_/g, " ")}</div>)}</div>
                  <div className="order-bottom"><span>Deliver to {order.address}</span><strong>₹{order.total}</strong><span>{new Date(order.created_at).toLocaleString()}</span></div>
                </article>;
              })}</div>}
          </section>}
          <footer className="page-footer"><span>twiggy <b>genie</b></span><span>Thoughtful ordering, from the first craving to the final yes.</span><button onClick={() => setPage("profile")}>Your preferences</button></footer>
        </main>
      </div>
    </div>
  );
}
