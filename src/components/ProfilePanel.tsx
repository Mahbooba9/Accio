import { FormEvent, useEffect, useState } from "react";
import { Check, MapPin, Plus, ShieldCheck, Trash2, UserRound } from "lucide-react";
import { Address, Profile, api } from "../api";

type Props = { token: string; profile: Profile; onSaved: (profile: Profile) => void };

export default function ProfilePanel({ token, profile, onSaved }: Props) {
  const [form, setForm] = useState<Profile>(profile);
  const [allergensText, setAllergensText] = useState(profile.allergens.join(", "));
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [address, setAddress] = useState({ label: "Home", line: "", city: profile.city });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function loadAddresses() {
    try { setAddresses(await api.addresses(token)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load addresses."); }
  }
  useEffect(() => { void loadAddresses(); }, [token]);
  useEffect(() => { setForm(profile); setAllergensText(profile.allergens.join(", ")); }, [profile]);

  async function saveProfile(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError(""); setMessage("");
    try {
      const saved = await api.updateProfile(token, { ...form, allergens: allergensText.split(",").map((item) => item.trim()).filter(Boolean) });
      onSaved(saved); setMessage("Your food preferences are saved.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save your profile."); }
    finally { setBusy(false); }
  }

  async function addAddress(event: FormEvent) {
    event.preventDefault();
    setError(""); setMessage("");
    try {
      await api.addAddress(token, { ...address, is_default: addresses.length === 0 });
      setAddress({ ...address, line: "" });
      setMessage("Delivery address added.");
      await loadAddresses();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not add address."); }
  }

  async function setDefault(id: number) {
    try { await api.setDefaultAddress(token, id); await loadAddresses(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not update the default address."); }
  }

  async function deleteAddress(id: number) {
    try { await api.deleteAddress(token, id); await loadAddresses(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not delete the address."); }
  }

  return (
    <section className="profile-layout">
      <div className="panel preferences-panel">
        <div className="panel-heading"><div className="profile-icon"><UserRound size={19} /></div><div><h2>Your food profile</h2><p>Genie uses these to make safer picks.</p></div></div>
        <form className="profile-form" onSubmit={saveProfile}>
          <label>Dietary preference<select value={form.diet} onChange={(e) => setForm({ ...form, diet: e.target.value as Profile["diet"] })}>
            <option value="veg">Vegetarian</option><option value="nonveg">Non-vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option>
          </select></label>
          <label>Allergens to avoid<input value={allergensText} onChange={(e) => setAllergensText(e.target.value)} placeholder="e.g. peanuts, dairy" /><small>Separate multiple allergens with commas.</small></label>
          <label>City<select value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })}>
            {["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"].map((city) => <option key={city}>{city}</option>)}
          </select></label>
          <label>Usual budget<input type="number" min={1} max={100000} value={form.budget} onChange={(e) => setForm({ ...form, budget: Number(e.target.value) })} /></label>
          <button className="button button-primary" type="submit" disabled={busy}>{busy ? "Saving..." : "Save preferences"} <Check size={15} /></button>
        </form>
        <div className="privacy-note"><ShieldCheck size={17} /><span>Your preferences are attached to your account and checked by the server before adding food to your cart.</span></div>
      </div>
      <div className="panel addresses-panel">
        <div className="panel-heading"><div className="profile-icon"><MapPin size={19} /></div><div><h2>Delivery addresses</h2><p>Add an address for more accurate delivery ETAs.</p></div></div>
        <div className="saved-addresses">{addresses.map((saved) => <div className="saved-address" key={saved.id}><span className="address-pin"><MapPin size={15} /></span><div className="saved-address-copy"><strong>{saved.label}{saved.is_default && <em>DEFAULT</em>}</strong><p>{saved.line}, {saved.city}</p></div><div className="address-actions">{!saved.is_default && <button type="button" onClick={() => void setDefault(saved.id)}>Make default</button>}<button type="button" aria-label={`Delete ${saved.label} address`} onClick={() => void deleteAddress(saved.id)}><Trash2 size={14} /></button></div></div>)}
          {addresses.length === 0 && <p className="address-hint">No saved address yet. Your city is used for a city-level travel estimate.</p>}
        </div>
        <form className="address-form" onSubmit={addAddress}>
          <div className="two-fields"><label>Label<input value={address.label} onChange={(e) => setAddress({ ...address, label: e.target.value })} maxLength={60} /></label><label>City<input value={address.city} onChange={(e) => setAddress({ ...address, city: e.target.value })} maxLength={100} /></label></div>
          <label>Address line<input required minLength={3} value={address.line} onChange={(e) => setAddress({ ...address, line: e.target.value })} placeholder="Apartment, street, locality" /></label>
          <button className="button button-outline" type="submit"><Plus size={16} /> Add address</button>
        </form>
      </div>
      {(message || error) && <div className={error ? "inline-error" : "inline-success"}>{error || message}</div>}
    </section>
  );
}
