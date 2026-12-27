import { useEffect, useState } from "react";
import { Clock3, Leaf, MapPin, Search, Star } from "lucide-react";
import { Dish, MenuRestaurant, Restaurant, api } from "../api";

type Props = { token: string; city: string; onAdded: () => void };
type Menu = { restaurant: MenuRestaurant; dishes: Dish[] };

export default function RestaurantDiscovery({ token, city, onAdded }: Props) {
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [query, setQuery] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [vegetarian, setVegetarian] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [addedDish, setAddedDish] = useState("");

  async function search() {
    setBusy(true);
    setError("");
    try {
      const result = await api.search(token, { city, query: query || undefined, cuisine: cuisine || undefined, vegetarian });
      setRestaurants(result.restaurants);
      if (menu && !result.restaurants.some((restaurant) => restaurant.id === menu.restaurant.id)) setMenu(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Restaurant search failed.");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => { void search(); }, [token, city, cuisine, vegetarian]);

  async function openMenu(restaurant: Restaurant) {
    try {
      const result = await api.menu(token, restaurant.id);
      setMenu(result);
      setAddedDish("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Menu could not be loaded.");
    }
  }

  async function addDish(dish: Dish) {
    try {
      await api.add(token, dish.id);
      setAddedDish(dish.id);
      setError("");
      onAdded();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not add that dish.");
    }
  }

  return (
    <section className="panel discovery-panel">
      <div className="panel-heading discovery-heading">
        <div><span className="eyebrow">GOOD FOOD, GOOD MOOD</span><h2>Discover nearby</h2><p><MapPin size={14} /> {city}</p></div>
        <span className="result-count">{restaurants.length} places</span>
      </div>
      <div className="discovery-controls">
        <label className="search-field"><Search size={16} /><input value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void search(); }} placeholder="Search restaurants or cuisine" /></label>
        <select value={cuisine} onChange={(e) => setCuisine(e.target.value)} aria-label="Filter cuisine">
          <option value="">All cuisines</option>
          {["Biryani", "Chinese", "Desserts", "Healthy", "North Indian", "Seafood", "South Indian", "Street Food"].map((item) => <option key={item}>{item}</option>)}
        </select>
        <label className="veg-filter"><input type="checkbox" checked={vegetarian} onChange={(e) => setVegetarian(e.target.checked)} /><Leaf size={15} /> Vegetarian</label>
        <button className="button button-outline" type="button" onClick={() => void search()} disabled={busy}>{busy ? "Searching..." : "Search"}</button>
      </div>
      {error && <div className="inline-error">{error}</div>}
      <div className="restaurant-grid">
        {restaurants.map((restaurant, index) => (
          <button type="button" className={`restaurant-card ${menu?.restaurant.id === restaurant.id ? "selected" : ""}`} key={restaurant.id} onClick={() => void openMenu(restaurant)}>
            <div className={`restaurant-art art-${index % 5}`}><span>{restaurant.cuisine.slice(0, 1)}</span><i>{restaurant.price_band <= 2 ? "FRESH PICK" : "LOCAL FAVOURITE"}</i></div>
            <div className="restaurant-card-content">
              <div className="restaurant-title"><strong>{restaurant.name}</strong><span><Star size={13} fill="currentColor" /> {restaurant.rating.toFixed(1)}</span></div>
              <p>{restaurant.cuisine} <b>·</b> {restaurant.matching_dish_count} dishes for you</p>
              <div className="restaurant-meta"><span><Clock3 size={13} /> {restaurant.delivery_eta_minutes} min</span><span>{restaurant.is_open ? <em className="open-label">Open now</em> : <em className="closed-label">Closed</em>}</span><span>{restaurant.distance_km} km</span></div>
            </div>
          </button>
        ))}
        {!busy && restaurants.length === 0 && <div className="empty-state"><span>🥣</span><h3>No matching places just yet</h3><p>Try a different search or relax one of your filters.</p></div>}
      </div>
      {menu && (
        <div className="menu-section">
          <div className="menu-section-title"><div><span className="eyebrow">THE GOOD STUFF</span><h3>{menu.restaurant.name}</h3></div><span>{menu.restaurant.open ? "Taking orders" : "Currently closed"}</span></div>
          <div className="dish-list">
            {menu.dishes.map((dish) => (
              <div className={`dish-row ${!dish.available_for_profile ? "dish-unavailable" : ""}`} key={dish.id}>
                <div className={`food-mark ${dish.veg_type === "veg" ? "mark-veg" : "mark-nonveg"}`}><i /></div>
                <div className="dish-detail"><strong>{dish.name}</strong><span>{dish.veg_type} · spice {dish.spice_level}/5 · {dish.prep_minutes} min</span>{dish.allergens.length > 0 && <small>Contains {dish.allergens.join(", ")}</small>}</div>
                <b className="dish-price">₹{dish.price}</b>
                <button className="add-button" type="button" disabled={!dish.available_for_profile || !menu.restaurant.open} onClick={() => void addDish(dish)}>{addedDish === dish.id ? "Added ✓" : dish.available_for_profile ? "Add +" : "Not for you"}</button>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
