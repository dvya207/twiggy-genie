import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowDown, ArrowRight, ArrowUpDown, ArrowUpRight, Check, ChevronDown, Clock3, CloudSun, Drumstick, Egg, IndianRupee, Leaf, MapPin, Minus, Plus, Search, ShieldCheck, ShoppingBag, Sparkles, Star, Trash2, UtensilsCrossed, X } from 'lucide-react';
import './styles.css';

const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/+$/, '');
const SPLIT_DEPLOY = Boolean(API_BASE);
const SESSION_KEY = 'twiggy_session_token';
const readStoredToken = () => {
  if (!SPLIT_DEPLOY) return '';
  try { return localStorage.getItem(SESSION_KEY) || ''; } catch { return ''; }
};
const storeToken = (value) => {
  if (!SPLIT_DEPLOY) return;
  try { value ? localStorage.setItem(SESSION_KEY, value) : localStorage.removeItem(SESSION_KEY); } catch { /* storage unavailable */ }
};
const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'];
const GUEST_PROFILE = { city: 'Bengaluru', address: 'City centre, Bengaluru', diet: 'veg', allergens: [], budget: 500 };
const DIETS = [
  { value: 'veg', label: 'Vegetarian', hint: 'No meat, fish or egg', icon: Leaf },
  { value: 'jain', label: 'Jain', hint: 'No root vegetables or egg', icon: Sparkles },
  { value: 'eggetarian', label: 'Eggetarian', hint: 'Vegetarian plus egg', icon: Egg },
  { value: 'nonveg', label: 'Non-veg', hint: 'No diet restriction', icon: Drumstick },
];
const dietLabel = (value) => DIETS.find(option => option.value === value)?.label || value;
const parseAllergens = (text) => Array.from(new Set(String(text || '').split(',').map(item => item.trim().toLowerCase()).filter(Boolean)));
const SORT_OPTIONS = [
  { value: 'Top rated', label: 'Top rated', hint: 'Highest ratings first', icon: Star },
  { value: 'Fastest delivery', label: 'Fastest delivery', hint: 'Shortest ETA to your door', icon: Clock3 },
  { value: 'Price: low to high', label: 'Price: low to high', hint: 'Most pocket-friendly first', icon: IndianRupee },
];
const CITY_OPTIONS = CITIES.map(city => ({ value: city, label: city, hint: `Kitchens around ${city}`, icon: MapPin }));
const DIET_OPTIONS = DIETS;
const money = (value) => `₹${Number(value || 0).toLocaleString('en-IN')}`;
const initialGreeting = () => {
  const hour = new Date().getHours();
  const part = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  return `${part}! I'm Twiggy — what are you craving?`;
};

const formatTraceResult = (toolName, result) => {
  if (!result || typeof result !== 'object') return JSON.stringify(result);
  
  // Show errors clearly
  if (result.error) return JSON.stringify({ error: result.error }, null, 2);
  
  // Clean up based on tool type
  const cleaned = { ...result };
  
  // Remove internal/redundant fields that users don't need
  delete cleaned.id;
  delete cleaned.user_id;
  delete cleaned.confirmation_id;
  delete cleaned.cart_hash;
  delete cleaned.expires_at;
  delete cleaned.consumed_at;
  delete cleaned.created_at;
  delete cleaned.updated_at;
  delete cleaned.placed_at;
  delete cleaned.cancelled_at;
  delete cleaned.token;
  delete cleaned.token_hash;
  delete cleaned.password_hash;
  
  // For restaurant searches, simplify the data
  if (toolName === 'search_restaurants' && cleaned.restaurants) {
    cleaned.restaurants = cleaned.restaurants.slice(0, 3).map(r => ({
      name: r.name,
      cuisine: r.cuisine,
      rating: r.rating,
      price_band: '₹'.repeat(r.price_band || 1),
      eta_minutes: r.eta_minutes,
      is_open: r.is_open
    }));
    if (result.restaurants?.length > 3) {
      cleaned.total_found = result.restaurants.length;
      cleaned.showing = 'first 3';
    }
  }
  
  // For menus, simplify dishes
  if (toolName === 'get_menu' && cleaned.dishes) {
    cleaned.restaurant = cleaned.restaurant?.name || 'Restaurant';
    cleaned.dishes = cleaned.dishes.slice(0, 5).map(d => ({
      name: d.name,
      price: money(d.price),
      veg_type: d.veg_type,
      available: d.available,
      ...(d.guardrail_reason ? { blocked: d.guardrail_reason } : {})
    }));
    if (result.dishes?.length > 5) {
      cleaned.total_dishes = result.dishes.length;
      cleaned.showing = 'first 5';
    }
  }
  
  // For cart, format prices
  if (cleaned.items && Array.isArray(cleaned.items)) {
    cleaned.items = cleaned.items.map(item => ({
      name: item.name,
      quantity: item.quantity,
      price: money(item.unit_price),
      total: money(item.line_total)
    }));
  }
  
  // Format money fields
  if (cleaned.total !== undefined) cleaned.total = money(cleaned.total);
  if (cleaned.subtotal !== undefined) cleaned.subtotal = money(cleaned.subtotal);
  if (cleaned.price !== undefined) cleaned.price = money(cleaned.price);
  
  // Simplify order info
  if (toolName === 'place_order' || toolName === 'track_order' || toolName === 'cancel_order') {
    return JSON.stringify({
      order_id: cleaned.order_id,
      status: cleaned.status,
      total: cleaned.total,
      eta_minutes: cleaned.eta_minutes,
      ...(cleaned.remaining_eta_minutes ? { remaining_minutes: cleaned.remaining_eta_minutes } : {})
    }, null, 2);
  }
  
  return JSON.stringify(cleaned, null, 2);
};

function PickMenu({ value, options, onChange, variant = 'pill', label = '', ariaLabel = '', icon: TriggerIcon, placeholder = 'Select', className = '', menuClassName = '' }) {
  const [open, setOpen] = useState(false);
  const [dropUp, setDropUp] = useState(false);
  const [alignRight, setAlignRight] = useState(false);
  const rootRef = useRef(null);

  useLayoutEffect(() => {
    if (!open) { setDropUp(false); setAlignRight(false); return undefined; }
    const root = rootRef.current;
    const menu = root?.querySelector('.pick-options');
    if (root && menu) {
      const rect = root.getBoundingClientRect();
      const modal = root.closest('.auth-modal');
      const modalRect = modal ? modal.getBoundingClientRect() : null;
      const limitTop = modalRect ? Math.max(0, modalRect.top + 8) : 0;
      const limitBottom = modalRect ? Math.min(window.innerHeight, modalRect.bottom - 8) : window.innerHeight;
      const menuHeight = menu.offsetHeight;
      const fitsBelow = limitBottom - rect.bottom >= menuHeight + 24;
      const fitsAbove = rect.top - limitTop >= menuHeight + 24;
      setDropUp(!fitsBelow && fitsAbove);
      if (variant !== 'field') {
        const limitRight = window.innerWidth - 8;
        const fitsLeft = rect.left + menu.offsetWidth <= limitRight;
        const fitsRight = rect.right - menu.offsetWidth >= 8;
        setAlignRight(!fitsLeft && fitsRight);
      }
    }
    const closeOnOutside = (event) => { if (rootRef.current && !rootRef.current.contains(event.target)) setOpen(false); };
    const closeOnEscape = (event) => { if (event.key === 'Escape') setOpen(false); };
    const closeOnMove = () => setOpen(false);
    document.addEventListener('mousedown', closeOnOutside);
    document.addEventListener('touchstart', closeOnOutside);
    document.addEventListener('keydown', closeOnEscape);
    window.addEventListener('scroll', closeOnMove, true);
    window.addEventListener('resize', closeOnMove);
    return () => {
      document.removeEventListener('mousedown', closeOnOutside);
      document.removeEventListener('touchstart', closeOnOutside);
      document.removeEventListener('keydown', closeOnEscape);
      window.removeEventListener('scroll', closeOnMove, true);
      window.removeEventListener('resize', closeOnMove);
    };
  }, [open, options.length, variant]);

  const current = options.find(option => option.value === value);
  const currentLabel = current ? current.label : placeholder;

  return (
    <div ref={rootRef} className={`pick-menu pick-${variant}${open ? ' open' : ''}${dropUp ? ' pick-up' : ''}${alignRight ? ' pick-align-right' : ''}${className ? ` ${className}` : ''}`}>
      <button type="button" className="pick-trigger" aria-haspopup="listbox" aria-expanded={open} aria-label={ariaLabel || label || placeholder} onClick={() => setOpen(previous => !previous)}>
        {variant === 'field' ? (
          <>
            {TriggerIcon && <span className="pick-leading"><TriggerIcon size={15} /></span>}
            <span className="pick-field-value">{currentLabel}</span>
          </>
        ) : (
          <>
            {TriggerIcon && <TriggerIcon size={14} className="pick-trigger-icon" />}
            <span className="pick-trigger-copy">{label && <small>{label}</small>}<strong>{currentLabel}</strong></span>
          </>
        )}
        <ChevronDown size={14} className="pick-chevron" />
      </button>
      {open && <div className={`pick-options${menuClassName ? ` ${menuClassName}` : ''}`} role="listbox" aria-label={ariaLabel || label || placeholder}>
        {options.map(option => {
          const active = option.value === value;
          const OptionIcon = option.icon || option.Icon;
          return (
            <button type="button" role="option" aria-selected={active} key={option.value} className={`pick-option${active ? ' active' : ''}`} onClick={() => { onChange(option.value); setOpen(false); }}>
              {OptionIcon && <span className="pick-option-icon"><OptionIcon size={15} /></span>}
              <span className="pick-option-copy"><strong>{option.label}</strong>{option.hint && <small>{option.hint}</small>}</span>
              {active && <Check size={15} className="pick-option-check" />}
            </button>
          );
        })}
      </div>}
    </div>
  );
}

function App() {
  const [token, setToken] = useState('');
  const [profile, setProfile] = useState(GUEST_PROFILE);
  const [restaurants, setRestaurants] = useState([]);
  const [query, setQuery] = useState('');
  const [cuisine, setCuisine] = useState('All kitchens');
  const [sort, setSort] = useState('Top rated');
  const [selected, setSelected] = useState(null);
  const [menu, setMenu] = useState([]);
  const [cart, setCart] = useState({ items: [], total: 0, eta_minutes: 0 });
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [chatText, setChatText] = useState('');
  const [messages, setMessages] = useState([{ role: 'genie', text: initialGreeting() }]);
  const [traces, setTraces] = useState([]);
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState('signup');
  const [profileMode, setProfileMode] = useState(false);
  const [auth, setAuth] = useState({ email: '', password: '' });
  const [authReady, setAuthReady] = useState(false);
  const [authError, setAuthError] = useState('');
  const [authInfo, setAuthInfo] = useState('');
  const [pendingProfileSetup, setPendingProfileSetup] = useState('');
  const [allergenText, setAllergenText] = useState('');
  const [showTrace, setShowTrace] = useState(false);
  const [suggestion, setSuggestion] = useState(null);
  const [memory, setMemory] = useState(null);
  const [orderStatus, setOrderStatus] = useState(null);
  const [showSuggestions, setShowSuggestions] = useState(true);
  const [showDropdownView, setShowDropdownView] = useState(false);
  const chatMessagesRef = useRef(null);
  const statusSourceRef = useRef(null);
  const discoverHeaderRef = useRef(null);

  async function request(path, options = {}) {
    const response = await fetch(`${API_BASE}${path}`, { credentials: 'include', ...options, headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}), ...options.headers } });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || payload.error || 'Something went wrong');
    return payload;
  }

  async function mcp(name, args = {}) {
    if (!token) throw new Error('Please sign in to continue');
    const response = await fetch(`${API_BASE}/mcp`, { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream', Authorization: `Bearer ${token}` }, body: JSON.stringify({ jsonrpc: '2.0', id: crypto.randomUUID(), method: 'tools/call', params: { name, arguments: args } }) });
    const payload = await response.json();
    const result = payload.result?.structuredContent;
    if (!response.ok || payload.error || payload.result?.isError) throw new Error(result?.error || payload.error?.message || 'MCP request failed');
    return result;
  }

  async function refreshCart() {
    try { setCart(await mcp('view_cart')); } catch (error) { setNotice(error.message); }
  }

  async function loadRestaurants() {
    if (!token) return;
    const params = new URLSearchParams({ city: profile.city });
    if (cuisine !== 'All kitchens') params.set('cuisine', cuisine);
    if (query.trim()) params.set('q', query.trim());
    try {
      const result = await request(`/api/restaurants?${params}`);
      setRestaurants(result.restaurants);
    } catch (error) { setNotice(error.message); }
  }

  async function loadSuggestions() {
    if (!token) return;
    try {
      const result = await request('/api/suggestions');
      setSuggestion(result.context);
      setMemory(result.memory);
    } catch { /* non-blocking */ }
  }

  useEffect(() => {
    let active = true;
    (async () => {
      const stored = readStoredToken();
      try {
        const response = await fetch(`${API_BASE}/api/auth/session`, {
          credentials: 'include',
          headers: stored ? { Authorization: `Bearer ${stored}` } : {},
        });
        if (response.ok) {
          const data = await response.json();
          if (active && data.token && data.profile?.email) {
            setToken(data.token);
            storeToken(data.token);
            setProfile(prev => ({ ...GUEST_PROFILE, ...prev, ...data.profile }));
            setAllergenText((data.profile.allergens || []).join(', '));
          }
        } else if (stored) {
          storeToken('');
        }
      } catch { /* stay on the account gate */ }
      finally { if (active) setAuthReady(true); }
    })();
    return () => { active = false; };
  }, []);
  useEffect(() => { if (token) request('/api/profile').then(setProfile).catch(error => setNotice(error.message)); }, [token]);
  useEffect(() => { if (token) { loadRestaurants(); refreshCart(); loadSuggestions(); } }, [token, profile.city, cuisine, query]);
  useEffect(() => { if (!notice) return; const timer = setTimeout(() => setNotice(''), 4000); return () => clearTimeout(timer); }, [notice]);
  useEffect(() => { const box = chatMessagesRef.current; if (box) box.scrollTop = box.scrollHeight; }, [messages, busy]);
  
  useEffect(() => {
    const headerEl = discoverHeaderRef.current;
    if (!headerEl) return;
    
    const handleScroll = () => {
      if (window.scrollY > 100) {
        headerEl.classList.add('scrolled');
      } else {
        headerEl.classList.remove('scrolled');
      }
    };
    
    window.addEventListener('scroll', handleScroll);
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  const cuisines = useMemo(() => ['All kitchens', ...new Set(restaurants.map(item => item.cuisine))], [restaurants]);
  const sortedRestaurants = useMemo(() => [...restaurants].sort((a, b) => sort === 'Fastest delivery' ? a.eta_minutes - b.eta_minutes : sort === 'Price: low to high' ? a.price_from - b.price_from : b.rating - a.rating), [restaurants, sort]);

  function watchOrder(orderId) {
    if (!orderId || !token) return;
    if (statusSourceRef.current) statusSourceRef.current.close();
    const src = new EventSource(`${API_BASE}/api/orders/${encodeURIComponent(orderId)}/stream?token=${encodeURIComponent(token)}`);
    statusSourceRef.current = src;
    const handleStatus = (event) => {
      try {
        const data = JSON.parse(event.data);
        setOrderStatus(data);
        setMessages(items => {
          const last = items[items.length - 1];
          const text = `Order ${data.order_id}: ${data.status.replaceAll('_', ' ').toLowerCase()}${data.remaining_eta_minutes ? ` (${data.remaining_eta_minutes} min left)` : ''}.`;
          if (last?.role === 'status' && last?.orderId === data.order_id && last?.status === data.status) return items;
          return [...items, { role: 'status', orderId: data.order_id, status: data.status, text }];
        });
        if (data.status === 'DELIVERED' || data.status === 'CANCELLED') { src.close(); loadSuggestions(); }
      } catch {}
    };
    // The backend emits named SSE events (`event: order_status`), which do not trigger onmessage.
    src.addEventListener('order_status', handleStatus);
    src.onmessage = handleStatus;
    src.onerror = () => { src.close(); };
  }

  async function openMenu(restaurant) {
    setBusy(true); setSelected(restaurant);
    try { const result = await request(`/api/restaurants/${restaurant.id}/menu`); setMenu(result.dishes); }
    catch (error) { setNotice(error.message); setSelected(null); }
    finally { setBusy(false); }
  }

  async function addDish(dish) {
    try { setBusy(true); setCart(await mcp('add_to_cart', { dish_id: dish.id, quantity: 1 })); setPreview(null); setNotice(`${dish.name} added to your bag`); }
    catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  }

  async function changeQuantity(item, quantity) {
    try {
      const result = await request(`/api/cart/items/${item.dish_id}`, { method: 'PATCH', body: JSON.stringify({ quantity }) });
      setCart(result); setPreview(null);
    } catch (error) { setNotice(error.message); }
  }

  async function checkout() {
    try { setBusy(true); const result = await mcp('preview_order'); setPreview(result); }
    catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  }

  async function placeOrder() {
    if (!preview) return;
    try {
      setBusy(true);
      const order = await mcp('place_order', { confirmation_id: preview.confirmation_id, ...(preview.requires_high_value_ack ? { high_value_ack: true } : {}) });
      setPreview(null); setCart({ items: [], total: 0, eta_minutes: 0 });
      setMessages(items => [...items, { role: 'genie', text: `Order ${order.order_id} is placed. Your order total is ${money(order.total)}; estimated delivery is ${order.eta_minutes} minutes.` }]);
      setNotice(`Order ${order.order_id} placed`);
      watchOrder(order.order_id);
      loadSuggestions();
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  }

  async function cancelOrder() {
    const orderId = orderStatus?.order_id;
    if (!orderId) return;
    try {
      setBusy(true);
      await mcp('cancel_order', { order_id: orderId });
      setOrderStatus(null);
      if (statusSourceRef.current) statusSourceRef.current.close();
      setMessages(items => [...items, { role: 'genie', text: `Order ${orderId} has been cancelled.` }]);
      setNotice(`Order cancelled`);
      loadSuggestions();
    } catch (error) {
      const message = error?.message || 'Could not cancel order';
      setNotice(message);
      setMessages(items => [...items, { role: 'genie', text: `I couldn't cancel order ${orderId}: ${message}` }]);
      // Re-sync the panel so an already-delivered order shows its true state and hides Cancel.
      try {
        const latest = await request(`/api/orders/${encodeURIComponent(orderId)}`);
        setOrderStatus(latest);
        if (latest.status === 'DELIVERED' || latest.status === 'CANCELLED') {
          if (statusSourceRef.current) statusSourceRef.current.close();
        }
      } catch { /* keep the current panel if refresh fails */ }
    }
    finally { setBusy(false); }
  }

  async function sendMessage(event, presetText) {
    event?.preventDefault?.();
    const text = String(presetText ?? chatText).trim();
    if (!text || busy) return;
    if (!token) { setNotice('Please sign in first'); return; }
    setMessages(items => [...items, { role: 'you', text }]); setChatText(''); setBusy(true);
    setTraces([]);
    // Streaming chat (G1) with tool-call trace
    let streamed = '';
    let finalResult = null;
    try {
      const response = await fetch(`${API_BASE}/api/agent/stream`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify({ text }) });
      if (!response.ok || !response.body) throw new Error('Could not reach Genie');
      const updateStreaming = (patch) => setMessages(items => {
        const copy = [...items];
        const last = copy[copy.length - 1];
        if (last?.role === 'genie' && last.streaming) copy[copy.length - 1] = { ...last, ...patch };
        return copy;
      });
      setMessages(items => [...items, { role: 'genie', text: 'Thinking...', streaming: true }]);
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const part of parts) {
          const lines = part.split('\n');
          const ev = (lines.find(l => l.startsWith('event:')) || '').replace('event:', '').trim();
          const dataLine = lines.find(l => l.startsWith('data:'));
          if (!dataLine) continue;
          let data;
          try { data = JSON.parse(dataLine.slice(5).trim()); } catch { continue; }
          if (ev === 'tool') { setTraces(items => [...items, data]); setShowTrace(true); if (!streamed) updateStreaming({ text: 'Checking options...' }); }
          if (ev === 'token') { streamed += (data.text || ''); updateStreaming({ text: streamed }); }
          if (ev === 'done') { finalResult = data; }
        }
      }
      if (finalResult) {
        const reply = typeof finalResult.reply === 'string' && finalResult.reply.trim() ? finalResult.reply : (streamed || "Sorry, I couldn't finish that response. Please try again.");
        setMessages(items => { const copy = [...items]; const last = copy[copy.length - 1]; if (last?.role === 'genie' && last.streaming) copy[copy.length - 1] = { ...last, text: reply, streaming: false }; return copy; });
        if (Array.isArray(finalResult.restaurants) && finalResult.restaurants.length > 0) setRestaurants(finalResult.restaurants);
        if (Array.isArray(finalResult.dishes) && finalResult.dishes.length > 0) {
          const mapped = finalResult.dishes
            .filter(d => d && d.restaurant && d.restaurant.id)
            .map(dish => [dish.restaurant.id, { ...dish.restaurant, eta_minutes: dish.restaurant.eta_minutes || 0, matching_dishes: 1, price_from: dish.price, price_to: dish.price }]);
          if (mapped.length > 0) setRestaurants([...new Map(mapped).values()]);
        }
        if (finalResult.cart && typeof finalResult.cart === 'object') setCart(finalResult.cart);
        if (finalResult.preview && typeof finalResult.preview === 'object') setPreview(finalResult.preview);
        if (Array.isArray(finalResult.traces) && finalResult.traces.length) { setTraces(finalResult.traces); setShowTrace(true); }
        const trackedOrderId = finalResult.order?.order_id || finalResult.order?.id;
        if (trackedOrderId) {
          if (finalResult.order?.status) setOrderStatus(finalResult.order);
          if (finalResult.order?.status !== 'CANCELLED' && finalResult.order?.status !== 'DELIVERED') watchOrder(trackedOrderId);
          loadSuggestions(); refreshCart();
        }
        if (finalResult.memory && typeof finalResult.memory === 'object') setMemory(finalResult.memory);
        if (finalResult.suggestion && typeof finalResult.suggestion === 'object') setSuggestion(finalResult.suggestion);
        if (Array.isArray(finalResult.profile_changes) && finalResult.profile_changes.length) { request('/api/profile').then(setProfile).catch(() => {}); loadSuggestions(); }
      } else {
        const fallback = streamed || "Sorry, I couldn't finish that response. Please try again.";
        setMessages(items => { const copy = [...items]; const last = copy[copy.length - 1]; if (last?.role === 'genie' && last.streaming) copy[copy.length - 1] = { ...last, text: fallback, streaming: false }; return copy; });
      }
    } catch (error) {
      const msg = error?.message || 'Something went wrong. Please try again.';
      setMessages(items => { const copy = [...items]; const last = copy[copy.length - 1]; if (last?.role === 'genie' && last.streaming) { copy[copy.length - 1] = { ...last, text: msg, streaming: false }; return copy; } return [...copy, { role: 'genie', text: msg }]; });
    } finally { setBusy(false); }
  }

  async function submitAuth(event) {
    event.preventDefault(); setBusy(true); setAuthError(''); setAuthInfo('');
    try {
      const endpoint = authMode === 'signup' ? '/api/auth/signup' : '/api/auth/login';
      const email = auth.email.trim();
      const body = authMode === 'signup'
        ? { email, password: auth.password, city: GUEST_PROFILE.city, address: GUEST_PROFILE.address, diet: GUEST_PROFILE.diet, allergens: [], budget: GUEST_PROFILE.budget }
        : { email, password: auth.password };
      const result = await fetch(`${API_BASE}${endpoint}`, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const data = await result.json().catch(() => ({}));
      const detail = typeof data.detail === 'string' ? data.detail : data.detail?.[0]?.msg || 'Account request failed';
      if (!result.ok) {
        if (authMode === 'signup' && result.status === 409) {
          setAuthMode('login');
          setAuth({ email, password: '' });
          setAuthError('An account with this email already exists. Please sign in with your password.');
          return;
        }
        if (result.status >= 500) {
          throw new Error('The account service is unavailable. For local setup, start the API with TWIGGY_DATA_DIR set to the supplied dataset folder.');
        }
        throw new Error(detail);
      }
      if (authMode === 'signup') {
        // Account created: clear the temporary signup session so the user signs in explicitly.
        try { await fetch(`${API_BASE}/api/auth/logout`, { method: 'POST', credentials: 'include' }); } catch { /* cookie expires on its own */ }
        setPendingProfileSetup(email.toLowerCase());
        setAuthMode('login');
        setAuth({ email, password: '' });
        setAuthInfo(`Account created for ${data.user.email}. Please sign in to open your dashboard.`);
        return;
      }
      setToken(data.token);
      storeToken(data.token);
      window.scrollTo(0, 0);
      setProfile(prev => ({ ...GUEST_PROFILE, ...prev, ...data.user, allergens: data.user.allergens || [] }));
      setAllergenText((data.user.allergens || []).join(', '));
      setPreview(null);
      setAuth({ email: '', password: '' });
      if (pendingProfileSetup && pendingProfileSetup === email.toLowerCase()) {
        setPendingProfileSetup('');
        setProfileMode(true);
        setAuthOpen(true);
        setNotice('');
      } else {
        setAuthOpen(false);
        setNotice('Welcome back!');
      }
    } catch (error) {
      const message = error instanceof TypeError
        ? 'Could not reach the account service. For local setup, start the API with TWIGGY_DATA_DIR set to the supplied dataset folder.'
        : error.message;
      setAuthError(message);
      setNotice(message);
    }
    finally { setBusy(false); }
  }

  function openProfile() {
    setProfileMode(true);
    setAuthOpen(true);
    setAllergenText((profile.allergens || []).join(', '));
    request('/api/profile').then(result => {
      setProfile(prev => ({ ...prev, ...result, allergens: result.allergens || [] }));
      setAllergenText((result.allergens || []).join(', '));
    }).catch(() => {});
  }

  async function saveProfile(event) {
    event.preventDefault(); setBusy(true);
    try {
      const allergens = parseAllergens(allergenText);
      const result = await request('/api/profile', { method: 'PATCH', body: JSON.stringify({ ...profile, allergens }) });
      setProfile(prev => ({ ...prev, ...result, allergens: result.allergens || [] }));
      setAllergenText((result.allergens || []).join(', '));
      setAuthOpen(false); setNotice('Your food profile is updated');
      loadSuggestions();
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  }

  async function signOut() {
    try { await request('/api/auth/logout', { method: 'POST' }); } catch { /* clear local state regardless */ }
    if (statusSourceRef.current) statusSourceRef.current.close();
    storeToken('');
    setToken('');
    setProfile(GUEST_PROFILE);
    setRestaurants([]);
    setMenu([]);
    setSelected(null);
    setQuery('');
    setCuisine('All kitchens');
    setSuggestion(null);
    setMemory(null);
    setCart({ items: [], total: 0, eta_minutes: 0 });
    setPreview(null);
    setOrderStatus(null);
    setTraces([]);
    setMessages([{ role: 'genie', text: initialGreeting() }]);
    setAuthOpen(false);
    setProfileMode(false);
    setAuthMode('signup');
    setAuth({ email: '', password: '' });
    setAuthError('');
    setAuthInfo('');
    setPendingProfileSetup('');
    setAllergenText('');
    setNotice('Signed out');
  }

  async function changeCity(city) {
    const updated = { ...profile, city };
    try {
      const result = await request('/api/profile', { method: 'PATCH', body: JSON.stringify(updated) });
      setProfile(result);
    } catch (error) { setProfile(updated); setNotice(error.message); }
  }

  const suggestionPick = suggestion?.suggestion;
  const usualDish = memory?.usual_dish;
  const usualRestaurant = memory?.usual_restaurant;
  const isSignedIn = Boolean(profile.email);

  if (!authReady) {
    return <div className="auth-gate"><div className="auth-gate-card auth-gate-loading"><span className="brand-mark"><UtensilsCrossed size={18} /></span><p>Checking your account…</p></div></div>;
  }

  if (!isSignedIn || !token) {
    return <div className="auth-gate">
      <div className="auth-gate-card">
        <div className="brand auth-gate-brand"><span className="brand-mark"><UtensilsCrossed size={18} /></span><span>twiggy<span className="brand-light">genie</span></span></div>
        <p className="section-overline">YOUR TABLE, YOUR RULES</p>
        <div className="auth-tabs"><button type="button" className={authMode === 'signup' ? 'active' : ''} onClick={() => { setAuthMode('signup'); setAuthError(''); setAuthInfo(''); }}>Sign up</button><button type="button" className={authMode === 'login' ? 'active' : ''} onClick={() => { setAuthMode('login'); setAuthError(''); setAuthInfo(''); }}>Sign in</button></div>
        <form onSubmit={submitAuth} className="auth-form">
          <div className="auth-group">
            <p className="auth-group-title">{authMode === 'signup' ? 'Create account' : 'Sign in'}</p>
            <label>Email
              <input type="email" name="email" required autoComplete="email" placeholder="you@example.com" value={auth.email} onChange={event => setAuth({ ...auth, email: event.target.value })} />
            </label>
            <label>Password
              <input type="password" name="password" required minLength={authMode === 'signup' ? 8 : undefined} autoComplete={authMode === 'signup' ? 'new-password' : 'current-password'} placeholder={authMode === 'signup' ? 'At least 8 characters' : 'Your password'} value={auth.password} onChange={event => setAuth({ ...auth, password: event.target.value })} />
            </label>
          </div>
          <button className="checkout-button" disabled={busy}>{authMode === 'signup' ? 'Create my account' : 'Sign in'} <ArrowRight size={16} /></button>
        </form>
        {authError && <p className="auth-error" role="alert">{authError}</p>}
        {authInfo && <p className="auth-info" role="status">{authInfo}</p>}
        <p className="auth-privacy"><ShieldCheck size={13} /> Allergy and diet checks are enforced by the ordering service.</p>
      </div>
      {notice && <div className="toast" role="status"><Check size={15} />{notice}<button onClick={() => setNotice('')} aria-label="Dismiss"><X size={14} /></button></div>}
    </div>;
  }

  return <div className="app-shell">
    <header className="topbar">
      <a className="brand" href="#top" aria-label="Twiggy Genie home"><span className="brand-mark"><UtensilsCrossed size={18} /></span><span>twiggy<span className="brand-light">genie</span></span></a>
      <div className="topbar-location"><PickMenu variant="header" value={profile.city} options={CITY_OPTIONS} onChange={changeCity} ariaLabel="Delivery city" icon={MapPin} /></div>
      <div className="topbar-actions"><button className="profile-button" onClick={openProfile}><span className="profile-dot" title={profile.email}>{(profile.email || 'T').slice(0, 1).toUpperCase()}</span><span className="profile-label">Your food profile</span><ChevronDown size={14} /></button><button className="bag-mobile" aria-label="Your bag" onClick={() => document.getElementById('bag')?.scrollIntoView({ behavior: 'smooth' })}><ShoppingBag size={18} /><span>{cart.items?.reduce((n, item) => n + item.quantity, 0) || 0}</span></button></div>
    </header>

    <main id="top" className="layout">
      <section className="discover-column">
        <div className="discover-header" ref={discoverHeaderRef}>
          <section className="welcome-row">
            <div><p className="welcome-kicker"><span className="live-dot" /> A little local magic</p><h1>Good food finds<br /><span>you.</span></h1><p className="welcome-copy">Thoughtful picks from kitchens around {profile.city}.</p></div>
            <div className="welcome-stamp" aria-hidden="true"><Sparkles size={20} /><span>Made for<br />your kind<br />of hungry.</span></div>
          </section>

          <form className="searchbar" onSubmit={event => event.preventDefault()}><Search size={19} /><label className="sr-only" htmlFor="dish-search">Search dishes, restaurants or cuisines</label><input id="dish-search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Try dosa, biryani, or a favorite kitchen" /><kbd>/</kbd></form>

          <section className="preference-strip" aria-label="Food preferences"><div className="preference-copy"><ShieldCheck size={17} /><span>Finding options for <b>{profile.diet === 'nonveg' ? 'all diets' : profile.diet}</b>{profile.allergens.length > 0 && <> · avoiding <b>{profile.allergens.join(', ')}</b></>}</span></div><button onClick={openProfile}>Edit preferences <ArrowUpRight size={14} /></button></section>
        </div>

        <div className="discover-content">
          {suggestion && showSuggestions && <section className="context-strip" aria-label="Suggestions">
            <div className="context-strip-header">
              <span className="context-strip-title">🌟 Suggestions for you</span>
              <button className="context-strip-close" onClick={() => setShowSuggestions(false)} aria-label="Hide suggestions"><X size={14} /></button>
            </div>
            <div className="context-card"><div className="context-icon"><CloudSun size={18} /></div><div><p className="context-label">Right now in {profile.city}</p><p className="context-main">{suggestion.weather?.summary}, {suggestion.weather?.temperature_c}°C · {suggestion.time?.slot?.replace('_', ' ')} ({suggestion.time?.label})</p>{suggestionPick && <p className="context-sub">Weather/time pick: <b>{suggestionPick.dish.name}</b> from {suggestionPick.restaurant.name} · {money(suggestionPick.dish.price)}</p>}</div><button className="context-action" onClick={() => sendMessage(null, 'Suggest something good for me based on time of day and weather')}>Suggest</button></div>
            {usualDish && usualRestaurant && <div className="context-card usual"><div className="context-icon usual"><Star size={16} /></div><div><p className="context-label">Your usual</p><p className="context-main">{usualDish.name} <span className="muted">from {usualRestaurant.name}</span></p><p className="context-sub">Based on your past orders. Safe for your current preferences.</p></div><button className="context-action" onClick={() => sendMessage(null, `Order my usual from ${usualRestaurant.name}`)}>Order usual</button></div>}
          </section>}
          
          {suggestion && !showSuggestions && <div className="suggestions-collapsed">
            <button onClick={() => setShowSuggestions(true)} className="suggestions-collapsed-btn">
              <Sparkles size={14} /> Show suggestions for you
            </button>
          </div>}
          
          <section className="restaurant-section">
            <div className="section-heading"><div><p className="section-overline">THE NEIGHBOURHOOD EDIT</p><h2>Places worth a plate</h2></div><div className="filter-controls"><PickMenu value={sort} options={SORT_OPTIONS} onChange={setSort} variant="pill" label="Sort by" ariaLabel="Sort restaurants" icon={ArrowUpDown} /><label className="view-toggle"><span className="sr-only">View mode</span><button className={`view-btn grid-view ${!showDropdownView ? 'active' : ''}`} onClick={() => setShowDropdownView(false)} aria-label="Grid view"><svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor"><rect x="1" y="1" width="6" height="6"/><rect x="9" y="1" width="6" height="6"/><rect x="1" y="9" width="6" height="6"/><rect x="9" y="9" width="6" height="6"/></svg></button><button className={`view-btn list-view ${showDropdownView ? 'active' : ''}`} onClick={() => setShowDropdownView(true)} aria-label="List view"><svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor"><rect x="1" y="2" width="14" height="2" rx="1"/><rect x="1" y="6" width="14" height="2" rx="1"/><rect x="1" y="10" width="14" height="2" rx="1"/></svg></button></label></div></div>
            <div className="cuisine-row" aria-label="Filter by cuisine">{cuisines.map(item => <button key={item} className={`cuisine-chip ${cuisine === item ? 'active' : ''}`} onClick={() => setCuisine(item)}>{item}</button>)}</div>
            {showDropdownView ? (
              <div className="restaurant-dropdown">
                <PickMenu variant="field" className="restaurant-pick" value="" options={sortedRestaurants.map(restaurant => ({ value: restaurant.id, label: restaurant.name, hint: `${restaurant.rating.toFixed(1)}★ · ${restaurant.eta_minutes} min · ${restaurant.cuisine}`, icon: UtensilsCrossed }))} onChange={id => { const restaurant = sortedRestaurants.find(item => item.id === id); if (restaurant) openMenu(restaurant); }} placeholder="Select a restaurant…" ariaLabel="Choose a restaurant" icon={UtensilsCrossed} />
                {sortedRestaurants.length > 16 && <p className="results-note">Showing all {restaurants.length} nearby kitchens</p>}
              </div>
            ) : (
              <>
                {sortedRestaurants.slice(0, 16).map((restaurant, index) => <article className="restaurant-row" key={restaurant.id}>
                  <button className={`restaurant-art art-${index % 5}`} aria-label={`Open ${restaurant.name} menu`} onClick={() => openMenu(restaurant)}><span className="art-number">{String(index + 1).padStart(2, '0')}</span><span className="art-label">{restaurant.cuisine.split(' ')[0]}</span><ArrowUpRight size={16} className="art-arrow" /></button>
                  <button className="restaurant-info" onClick={() => openMenu(restaurant)}><span className="restaurant-name-line"><h3>{restaurant.name}</h3><span className="rating"><Star size={13} fill="currentColor" />{restaurant.rating.toFixed(1)}</span></span><span className="restaurant-meta">{restaurant.cuisine}<i>·</i>{restaurant.price_band === 1 ? '₹' : '₹'.repeat(restaurant.price_band)}<i>·</i>{restaurant.eta_minutes} min</span><span className="restaurant-description">{restaurant.description}</span></button>
                  <button className="menu-link" onClick={() => openMenu(restaurant)}>Menu <ArrowRight size={15} /></button>
                </article>)}
                {!sortedRestaurants.length && <div className="empty-results"><Search size={24} /><h3>No kitchens found just yet</h3><p>Try another dish or choose a different cuisine.</p><button onClick={() => { setQuery(''); setCuisine('All kitchens'); }}>Clear filters</button></div>}
              </>
            )}
            {restaurants.length > 16 && !showDropdownView && <p className="results-note">Showing a curated 16 of {restaurants.length} nearby kitchens</p>}
          </section>
        </div>
      </section>

      <aside className="side-column">
        <section className="genie-panel" aria-labelledby="genie-title"><div className="genie-head"><div className="genie-avatar"><Sparkles size={18} /></div><div><h2 id="genie-title">Ask Twiggy</h2><p><span className="live-dot" /> Here for your cravings</p></div><button className="panel-more" aria-label="Show tool activity" onClick={() => setShowTrace(value => !value)}><ArrowDown size={16} /></button></div>
          <div className="chat-messages" aria-live="polite" ref={chatMessagesRef}>{messages.map((message, index) => <div key={index} className={`chat-message ${message.role} ${message.streaming ? 'streaming' : ''}`}><span className="message-name">{message.role === 'you' ? 'YOU' : message.role === 'status' ? 'ORDER STATUS' : 'TWIGGY'}</span><p>{message.text}{message.streaming && <span className="cursor">▍</span>}</p></div>)}{busy && !messages[messages.length - 1]?.streaming && <div className="typing"><i /><i /><i /><span>Finding a good one</span></div>}</div>
          <form className="chat-input" onSubmit={sendMessage}><label className="sr-only" htmlFor="chat-text">Message Twiggy</label><input id="chat-text" value={chatText} onChange={event => setChatText(event.target.value)} placeholder="I'm craving something…" /><button type="submit" disabled={!chatText.trim() || busy} aria-label="Send message"><ArrowRight size={18} /></button></form>
          {showTrace && traces.length > 0 && <div className="tool-trace"><div className="trace-title"><span>Tool activity</span><button onClick={() => setShowTrace(false)} aria-label="Hide tool activity"><X size={14} /></button></div>{traces.slice(-6).map((trace, index) => <details key={index}><summary><span className="trace-check"><Check size={12} /></span>{trace.tool}</summary><pre>{formatTraceResult(trace.tool, trace.result)}</pre></details>)}</div>}
          <p className="genie-footnote"><ShieldCheck size={13} /> Your diet and allergy preferences stay in view.</p>
        </section>

        <section className="cart-panel" id="bag" aria-labelledby="cart-title"><div className="cart-heading"><div><p className="section-overline">YOUR PICKS</p><h2 id="cart-title">The bag <span>{cart.items?.reduce((n, item) => n + item.quantity, 0) || 0}</span></h2></div><ShoppingBag size={19} /></div>
          {!cart.items?.length ? <div className="cart-empty"><div className="empty-bag"><ShoppingBag size={20} /></div><h3>A good meal starts here</h3><p>Open a kitchen and add something that sounds lovely.</p></div> : <>
            <div className="cart-items">{cart.items.map(item => <div className="cart-item" key={item.dish_id}><div className="diet-marker" aria-label={item.veg_type}>{item.veg_type === 'veg' ? 'V' : item.veg_type === 'eggetarian' ? 'E' : 'N'}</div><div className="cart-item-main"><strong>{item.name}</strong><span>{item.restaurant_name}</span><span>{money(item.unit_price)} each</span></div><div className="quantity-control"><button aria-label={`Remove one ${item.name}`} onClick={() => changeQuantity(item, item.quantity - 1)}>{item.quantity === 1 ? <Trash2 size={13} /> : <Minus size={13} />}</button><span>{item.quantity}</span><button aria-label={`Add one ${item.name}`} onClick={() => changeQuantity(item, item.quantity + 1)}><Plus size={13} /></button></div><strong className="line-total">{money(item.line_total)}</strong></div>)}</div>
            <div className="cart-summary"><div><span>Subtotal</span><strong>{money(cart.total)}</strong></div><div><span><Clock3 size={14} /> Around your door</span><strong>{cart.eta_minutes} min</strong></div>{cart.over_budget && <p className="budget-note">Over your usual {money(profile.budget)} budget. You can still review the order.</p>}{cart.requires_high_value_ack && <p className="budget-note">Orders over ₹2,000 need one more confirmation.</p>}</div>
            {!preview ? <button className="checkout-button" disabled={busy} onClick={checkout}>Review order <ArrowRight size={17} /></button> : <div className="preview-box"><div className="preview-title"><span><ShieldCheck size={16} /> Ready when you are</span><button aria-label="Dismiss preview" onClick={() => setPreview(null)}><X size={14} /></button></div><p>{preview.items.length} items · {money(preview.total)} · about {preview.eta_minutes} min</p>{preview.requires_high_value_ack && <p className="high-value-note">By confirming, you acknowledge this order exceeds ₹2,000.</p>}<button className="checkout-button" disabled={busy} onClick={placeOrder}>{busy ? 'Placing…' : 'Confirm & place order'} <Check size={16} /></button></div>}
            <p className="secure-note"><ShieldCheck size={13} /> Nothing is ordered until you confirm.</p>
          </>}
        </section>
        {orderStatus && <section className="status-panel"><p className="section-overline">LIVE ORDER STATUS</p><div className="status-row"><span className="live-dot" /><strong>{orderStatus.order_id}</strong><span className="status-pill">{orderStatus.status?.replaceAll('_',' ')}</span></div><p className="status-meta">{orderStatus.remaining_eta_minutes ? `${orderStatus.remaining_eta_minutes} min remaining` : 'Delivered / updated'} · updates pushed live (SSE)</p>{(orderStatus.status === 'PLACED' || orderStatus.status === 'ACCEPTED') && <button className="cancel-order-button" disabled={busy} onClick={cancelOrder}><X size={14} /> Cancel order</button>}</section>}
        <section className="local-note"><div className="local-note-mark">tg.</div><p><strong>Good choices, thoughtfully made.</strong><br />Every pick respects your food profile.</p></section>
      </aside>
    </main>

    {selected && <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setSelected(null); }}><section className="menu-modal" role="dialog" aria-modal="true" aria-labelledby="menu-title"><div className="modal-topline"><div><p className="section-overline">{selected.cuisine} · {selected.eta_minutes} MIN AWAY</p><h2 id="menu-title">{selected.name}</h2><p className="modal-description">{selected.description}</p></div><button className="close-button" onClick={() => setSelected(null)} aria-label="Close menu"><X size={19} /></button></div><div className="menu-list">{menu.map(dish => <article className={`dish-row ${!dish.available ? 'unavailable' : ''}`} key={dish.id}><div className={`diet-marker ${dish.veg_type === 'nonveg' ? 'nonveg' : ''}`}>{dish.veg_type === 'egg' ? 'E' : dish.veg_type === 'veg' ? 'V' : 'N'}</div><div className="dish-details"><h3>{dish.name}</h3><p>{dish.jain_friendly ? 'Jain friendly' : dish.diet_tag} <i>·</i> spice {dish.spice_level}/5 <i>·</i> {dish.prep_minutes} min</p>{dish.allergens?.length > 0 && <span className="allergen-note">Contains {dish.allergens.join(', ')}</span>}{dish.guardrail_reason && <span className="blocked-reason"><ShieldCheck size={12} />{dish.guardrail_reason}</span>}</div><div className="dish-buy"><strong>{money(dish.price)}</strong><button disabled={!dish.available || busy || !selected.is_open} onClick={() => addDish(dish)} aria-label={`Add ${dish.name} to bag`}>{dish.available && selected.is_open ? <Plus size={16} /> : <X size={15} />}</button></div></article>)}</div><div className="modal-bottom"><span><ShieldCheck size={14} /> Safe choices are checked before they reach your bag.</span><button onClick={() => setSelected(null)}>Done <Check size={15} /></button></div></section></div>}

    {authOpen && <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setAuthOpen(false); }}><section className="auth-modal" role="dialog" aria-modal="true" aria-labelledby="auth-title"><button className="close-button auth-close" onClick={() => setAuthOpen(false)} aria-label="Close profile"><X size={19} /></button><p className="section-overline">YOUR TABLE, YOUR RULES</p><h2 id="auth-title">{profileMode ? 'Your food profile.' : authMode === 'signup' ? 'Make it yours.' : 'Welcome back.'}</h2>{!profileMode && <div className="auth-tabs"><button type="button" className={authMode === 'signup' ? 'active' : ''} onClick={() => setAuthMode('signup')}>Create account</button><button type="button" className={authMode === 'login' ? 'active' : ''} onClick={() => setAuthMode('login')}>Sign in</button></div>}{profileMode && <div className="profile-summary" aria-label="Your saved account details"><div><span>Email</span><strong>{profile.email}</strong></div><div><span>Delivery city</span><strong>{profile.city}</strong></div><div><span>Delivery address</span><strong>{profile.address || `City centre, ${profile.city}`}</strong></div><div><span>Diet</span><strong>{dietLabel(profile.diet)}</strong></div><div><span>Allergens</span><strong>{profile.allergens.length ? profile.allergens.join(', ') : 'None'}</strong></div><div><span>Default budget</span><strong>{money(profile.budget)}</strong></div></div>}<form onSubmit={profileMode ? saveProfile : submitAuth} className="auth-form">{!profileMode && <><label>Email<input type="email" required autoComplete="email" placeholder="you@example.com" value={auth.email} onChange={event => setAuth({ ...auth, email: event.target.value })} /></label><label>Password<input type="password" required minLength={authMode === 'signup' ? 8 : undefined} autoComplete={authMode === 'signup' ? 'new-password' : 'current-password'} placeholder={authMode === 'signup' ? 'At least 8 characters' : 'Your password'} value={auth.password} onChange={event => setAuth({ ...auth, password: event.target.value })} /></label></>}{profileMode && <><div className="auth-field"><span className="auth-field-label">Delivery city</span><PickMenu variant="field" value={profile.city} options={CITY_OPTIONS} onChange={city => setProfile({ ...profile, city, ...(profileMode ? {} : { address: '' }) })} ariaLabel="Delivery city" icon={MapPin} /></div><label>Delivery address<input required maxLength={300} autoComplete="street-address" placeholder={`Street or neighbourhood in ${profile.city}`} value={profile.address || ''} onChange={event => setProfile({ ...profile, address: event.target.value })} /></label><div className="auth-field"><span className="auth-field-label">Diet preference</span><PickMenu variant="field" value={profile.diet} options={DIET_OPTIONS} onChange={diet => setProfile({ ...profile, diet })} ariaLabel="Diet preference" icon={UtensilsCrossed} /></div><label>Allergens to avoid <small>comma separated, optional</small><input placeholder="e.g. peanut, dairy" value={allergenText} onChange={event => setAllergenText(event.target.value)} /></label><label>Default budget (₹)<input type="number" min="0" step="50" value={profile.budget} onChange={event => setProfile({ ...profile, budget: Number(event.target.value) })} /></label></>}<button className="checkout-button" disabled={busy}>{profileMode ? 'Save preferences' : authMode === 'signup' ? 'Create account' : 'Sign in'} <ArrowRight size={16} /></button></form>{profileMode && !profile.email && <button type="button" className="auth-switch" onClick={() => { setProfileMode(false); setAuthMode('signup'); }}>Create an account or sign in</button>}<p className="auth-privacy"><ShieldCheck size={13} /> Allergy and diet checks are enforced by the ordering service.</p></section></div>}

    {notice && <div className="toast" role="status"><Check size={15} />{notice}<button onClick={() => setNotice('')} aria-label="Dismiss"><X size={14} /></button></div>}
    <footer className="site-footer"><span>© Twiggy Genie</span><span>Good food, with your preferences in mind.</span><span className="footer-actions"><button onClick={signOut}>Sign out</button></span></footer>
  </div>;
}

createRoot(document.getElementById('root')).render(<App />);
