const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

export type Profile = {
  id?: number;
  email?: string;
  diet: "veg" | "nonveg" | "jain" | "eggetarian";
  allergens: string[];
  city: string;
  budget: number;
};

export type Dish = {
  id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  available_for_profile: boolean;
};

export type Restaurant = {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  price_band: number;
  is_open: boolean;
  open_hours: string;
  delivery_eta_minutes: number;
  distance_km: number;
  matching_dish_count: number;
};
export type MenuRestaurant = {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  open: boolean;
  open_hours: string;
};

export type CartLine = {
  dish_id: string;
  name: string;
  restaurant_id: string;
  restaurant_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
};

export type Cart = { items: CartLine[]; subtotal: number; delivery_fee: number; total: number; currency: string };
export type Preview = Cart & {
  restaurant_name: string;
  address: string | null;
  requires_reconfirmation: boolean;
  confirmation_id: string | null;
  reconfirmation_id: string | null;
  confirmation_expires_in_seconds: number | null;
};
export type Order = {
  order_id: string;
  status: string;
  total: number;
  address: string;
  restaurant_id: string;
  items: { name: string; quantity: number; unit_price: number }[];
  created_at: string;
};
export type Address = { id: number; label: string; line: string; city: string; is_default: boolean };
export type AgentMessage = { role: "user" | "assistant"; content: string };
export type ToolCall = { name: string; arguments: Record<string, unknown>; result: unknown; error: string | null };

async function request<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...init?.headers
    }
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  async login(email: string, password: string) {
    return fetch(`${API_URL}/api/auth/login`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password })
    }).then(parseResponse<{ token: string; profile: Profile }>);
  },
  async register(input: Profile & { email: string; password: string }) {
    return fetch(`${API_URL}/api/auth/register`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input)
    }).then(parseResponse<{ token: string; profile: Profile }>);
  },
  async evalToken(profile: Profile) {
    return fetch(`${API_URL}/api/eval/token`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(profile)
    }).then(parseResponse<{ token: string }>);
  },
  profile: (token: string) => request<Profile>("/api/profile", token),
  addresses: (token: string) => request<Address[]>("/api/addresses", token),
  addAddress: (token: string, address: { label: string; line: string; city: string; is_default: boolean }) =>
    request<Address>("/api/addresses", token, { method: "POST", body: JSON.stringify(address) }),
  setDefaultAddress: (token: string, id: number) =>
    request<{ id: number; is_default: boolean }>(`/api/addresses/${id}/default`, token, { method: "PUT" }),
  deleteAddress: (token: string, id: number) => request<void>(`/api/addresses/${id}`, token, { method: "DELETE" }),
  updateProfile: (token: string, profile: Profile) =>
    request<Profile>("/api/profile", token, { method: "PUT", body: JSON.stringify(profile) }),
  search: (token: string, filters: Record<string, unknown>) =>
    request<{ restaurants: Restaurant[] }>("/api/restaurants/search", token, { method: "POST", body: JSON.stringify(filters) }),
  menu: (token: string, id: string) => request<{ restaurant: MenuRestaurant; dishes: Dish[] }>(`/api/restaurants/${id}/menu`, token),
  cart: (token: string) => request<Cart>("/api/cart", token),
  add: (token: string, dish_id: string, quantity = 1, replace_quantity = false) =>
    request<Cart>("/api/cart/items", token, { method: "POST", body: JSON.stringify({ dish_id, quantity, replace_quantity }) }),
  remove: (token: string, dishId: string) =>
    request<Cart>(`/api/cart/items/${dishId}`, token, { method: "DELETE" }),
  clearCart: (token: string) => request<Cart>("/api/cart", token, { method: "DELETE" }),
  preview: (token: string, user_reconfirmed_over_2000 = false, reconfirmation_id?: string | null) =>
    request<Preview>("/api/orders/preview", token, {
      method: "POST",
      body: JSON.stringify({ user_reconfirmed_over_2000, reconfirmation_id })
    }),
  placeOrder: (token: string, confirmation_id: string) =>
    request<{ order_id: string; status: string; total: number }>("/api/orders", token, { method: "POST", body: JSON.stringify({ confirmation_id }) }),
  orders: (token: string) => request<Order[]>("/api/orders", token),
  advanceOrders: (token: string) =>
    request<{ advanced_orders: number }>("/api/simulator/advance", token, { method: "POST" }),
  chat: (token: string, message: string, history: AgentMessage[], tool_context: ToolCall[]) =>
    request<{ reply: string; tool_calls: ToolCall[]; cart: Cart }>("/api/agent/chat", token, {
      method: "POST", body: JSON.stringify({ message, history, tool_context })
    })
};

async function parseResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}
