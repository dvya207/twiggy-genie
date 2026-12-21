import React, { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowDown, ArrowRight, ArrowUpRight, Check, ChevronDown, Clock3, MapPin, Minus, Plus, Search, ShieldCheck, ShoppingBag, Sparkles, Star, Trash2, UtensilsCrossed, X } from 'lucide-react';
import './styles.css';

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'];
const money = (value) => `₹${Number(value || 0).toLocaleString('en-IN')}`;

function App() {
  const [token, setToken] = useState('');
  const [profile, setProfile] = useState({ city: 'Bengaluru', address: 'City centre, Bengaluru', diet: 'veg', allergens: [], budget: 500 });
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
  const [messages, setMessages] = useState([{ role: 'genie', text: 'Tell me what you’re craving. I’ll find something good nearby—and keep your food preferences in mind.' }]);
  const [traces, setTraces] = useState([]);
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState('signup');
  const [profileMode, setProfileMode] = useState(false);
  const [auth, setAuth] = useState({ email: '', password: '' });
  const [showTrace, setShowTrace] = useState(false);

  async function request(path, options = {}) {
    const response = await fetch(path, { ...options, headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}), ...options.headers } });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || payload.error || 'Something went wrong');
    return payload;
  }

  async function ensureSession(city = profile.city, diet = profile.diet) {
    if (token) return token;
    const result = await fetch(`/api/agent/token?city=${encodeURIComponent(city)}`, { credentials: 'same-origin' });
    const payload = await result.json();
    if (!result.ok) throw new Error(payload.detail || 'Could not start a session');
    setToken(payload.token);
    setProfile(payload.profile);
    return payload.token;
  }

  async function mcp(name, args = {}) {
    const activeToken = token || await ensureSession();
    const response = await fetch('/mcp', { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream', Authorization: `Bearer ${activeToken}` }, body: JSON.stringify({ jsonrpc: '2.0', id: crypto.randomUUID(), method: 'tools/call', params: { name, arguments: args } }) });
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

  useEffect(() => { ensureSession().catch(error => setNotice(error.message)); }, []);
  useEffect(() => { if (token) request('/api/profile').then(setProfile).catch(error => setNotice(error.message)); }, [token]);
  useEffect(() => { if (token) { loadRestaurants(); refreshCart(); } }, [token, profile.city, cuisine, query]);
  useEffect(() => { if (!notice) return; const timer = setTimeout(() => setNotice(''), 4000); return () => clearTimeout(timer); }, [notice]);

  const cuisines = useMemo(() => ['All kitchens', ...new Set(restaurants.map(item => item.cuisine))], [restaurants]);
  const sortedRestaurants = useMemo(() => [...restaurants].sort((a, b) => sort === 'Fastest delivery' ? a.eta_minutes - b.eta_minutes : sort === 'Price: low to high' ? a.price_from - b.price_from : b.rating - a.rating), [restaurants, sort]);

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
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  }

  async function sendMessage(event) {
    event?.preventDefault();
    const text = chatText.trim();
    if (!text || busy) return;
    setMessages(items => [...items, { role: 'you', text }]); setChatText(''); setBusy(true);
    try {
      const result = await request('/api/agent/message', { method: 'POST', body: JSON.stringify({ text }) });
      setMessages(items => [...items, { role: 'genie', text: result.reply }]);
      if (result.restaurants) setRestaurants(result.restaurants);
      if (result.dishes?.length) setRestaurants([...new Map(result.dishes.map(dish => [dish.restaurant.id, { ...dish.restaurant, eta_minutes: dish.restaurant.eta_minutes || 0, matching_dishes: 1, price_from: dish.price, price_to: dish.price }])).values()]);
      if (result.cart) setCart(result.cart);
      if (result.preview) setPreview(result.preview);
      if (result.traces?.length) setTraces(items => [...items, ...result.traces]);
      setShowTrace(Boolean(result.traces?.length));
    } catch (error) { setMessages(items => [...items, { role: 'genie', text: error.message }]); }
    finally { setBusy(false); }
  }

  async function submitAuth(event) {
    event.preventDefault(); setBusy(true);
    try {
      const endpoint = authMode === 'signup' ? '/api/auth/signup' : '/api/auth/login';
      const body = authMode === 'signup' ? { ...auth, ...profile } : auth;
      const result = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const data = await result.json();
      if (!result.ok) throw new Error(data.detail || 'Account request failed');
      setToken(data.token); setProfile(data.user); setAuthOpen(false); setNotice('You’re signed in');
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  }

  function openProfile() {
    setProfileMode(Boolean(token));
    setAuthOpen(true);
  }

  async function saveProfile(event) {
    event.preventDefault(); setBusy(true);
    try {
      const result = await request('/api/profile', { method: 'PATCH', body: JSON.stringify(profile) });
      setProfile(result); setAuthOpen(false); setNotice('Your food profile is updated');
    } catch (error) { setNotice(error.message); }
    finally { setBusy(false); }
  }

  async function changeCity(city) {
    const updated = { ...profile, city };
    try {
      const result = await request('/api/profile', { method: 'PATCH', body: JSON.stringify(updated) });
      setProfile(result);
    } catch (error) { setProfile(updated); setNotice(error.message); }
  }

  return <div className="app-shell">
    <header className="topbar">
      <a className="brand" href="#top" aria-label="Twiggy Genie home"><span className="brand-mark"><UtensilsCrossed size={18} /></span><span>twiggy<span className="brand-light">genie</span></span></a>
      <div className="topbar-location"><MapPin size={16} /><label htmlFor="city-select" className="sr-only">Delivery city</label><select id="city-select" value={profile.city} onChange={event => changeCity(event.target.value)}>{CITIES.map(city => <option key={city}>{city}</option>)}</select><ChevronDown size={14} /></div>
      <div className="topbar-actions"><button className="profile-button" onClick={openProfile}><span className="profile-dot">{profile.diet.slice(0, 1).toUpperCase()}</span><span className="profile-label">{token ? 'Your food profile' : 'Sign in'}</span><ChevronDown size={14} /></button><button className="bag-mobile" aria-label="Your bag" onClick={() => document.getElementById('bag')?.scrollIntoView({ behavior: 'smooth' })}><ShoppingBag size={18} /><span>{cart.items?.reduce((n, item) => n + item.quantity, 0) || 0}</span></button></div>
    </header>

    <main id="top" className="layout">
      <section className="discover-column">
        <section className="welcome-row">
          <div><p className="welcome-kicker"><span className="live-dot" /> A little local magic</p><h1>Good food finds<br /><span>you.</span></h1><p className="welcome-copy">Thoughtful picks from kitchens around {profile.city}.</p></div>
          <div className="welcome-stamp" aria-hidden="true"><Sparkles size={20} /><span>Made for<br />your kind<br />of hungry.</span></div>
        </section>

        <form className="searchbar" onSubmit={event => event.preventDefault()}><Search size={19} /><label className="sr-only" htmlFor="dish-search">Search dishes, restaurants or cuisines</label><input id="dish-search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Try dosa, biryani, or a favorite kitchen" /><kbd>/</kbd></form>

        <section className="preference-strip" aria-label="Food preferences"><div className="preference-copy"><ShieldCheck size={17} /><span>Finding options for <b>{profile.diet === 'nonveg' ? 'all diets' : profile.diet}</b>{profile.allergens.length > 0 && <> · avoiding <b>{profile.allergens.join(', ')}</b></>}</span></div><button onClick={openProfile}>Edit preferences <ArrowUpRight size={14} /></button></section>

        <section className="restaurant-section">
          <div className="section-heading"><div><p className="section-overline">THE NEIGHBOURHOOD EDIT</p><h2>Places worth a plate</h2></div><label className="sort-select"><span className="sr-only">Sort restaurants</span><select value={sort} onChange={event => setSort(event.target.value)}><option>Top rated</option><option>Fastest delivery</option><option>Price: low to high</option></select><ChevronDown size={14} /></label></div>
          <div className="cuisine-row" aria-label="Filter by cuisine">{cuisines.map(item => <button key={item} className={`cuisine-chip ${cuisine === item ? 'active' : ''}`} onClick={() => setCuisine(item)}>{item}</button>)}</div>
          <div className="restaurant-list">
            {sortedRestaurants.slice(0, 16).map((restaurant, index) => <article className="restaurant-row" key={restaurant.id}>
              <button className={`restaurant-art art-${index % 5}`} aria-label={`Open ${restaurant.name} menu`} onClick={() => openMenu(restaurant)}><span className="art-number">{String(index + 1).padStart(2, '0')}</span><span className="art-label">{restaurant.cuisine.split(' ')[0]}</span><ArrowUpRight size={16} className="art-arrow" /></button>
              <button className="restaurant-info" onClick={() => openMenu(restaurant)}><span className="restaurant-name-line"><h3>{restaurant.name}</h3><span className="rating"><Star size={13} fill="currentColor" />{restaurant.rating.toFixed(1)}</span></span><span className="restaurant-meta">{restaurant.cuisine}<i>·</i>{restaurant.price_band === 1 ? '₹' : '₹'.repeat(restaurant.price_band)}<i>·</i>{restaurant.eta_minutes} min</span><span className="restaurant-description">{restaurant.description}</span></button>
              <button className="menu-link" onClick={() => openMenu(restaurant)}>Menu <ArrowRight size={15} /></button>
            </article>)}
            {!sortedRestaurants.length && <div className="empty-results"><Search size={24} /><h3>No kitchens found just yet</h3><p>Try another dish or choose a different cuisine.</p><button onClick={() => { setQuery(''); setCuisine('All kitchens'); }}>Clear filters</button></div>}
          </div>
          {restaurants.length > 16 && <p className="results-note">Showing a curated 16 of {restaurants.length} nearby kitchens</p>}
        </section>
      </section>

      <aside className="side-column">
        <section className="genie-panel" aria-labelledby="genie-title"><div className="genie-head"><div className="genie-avatar"><Sparkles size={18} /></div><div><h2 id="genie-title">Ask Twiggy</h2><p><span className="live-dot" /> Here for your cravings</p></div><button className="panel-more" aria-label="Show tool activity" onClick={() => setShowTrace(value => !value)}><ArrowDown size={16} /></button></div>
          <div className="chat-messages" aria-live="polite">{messages.map((message, index) => <div key={index} className={`chat-message ${message.role}`}><span className="message-name">{message.role === 'you' ? 'YOU' : 'TWIGGY'}</span><p>{message.text}</p></div>)}{busy && <div className="typing"><i /><i /><i /><span>Finding a good one</span></div>}</div>
          <form className="chat-input" onSubmit={sendMessage}><label className="sr-only" htmlFor="chat-text">Message Twiggy</label><input id="chat-text" value={chatText} onChange={event => setChatText(event.target.value)} placeholder="I’m craving something…" /><button type="submit" disabled={!chatText.trim() || busy} aria-label="Send message"><ArrowRight size={18} /></button></form>
          {showTrace && traces.length > 0 && <div className="tool-trace"><div className="trace-title"><span>Tool activity</span><button onClick={() => setShowTrace(false)} aria-label="Hide tool activity"><X size={14} /></button></div>{traces.slice(-4).map((trace, index) => <details key={index}><summary><span className="trace-check"><Check size={12} /></span>{trace.tool}</summary><pre>{JSON.stringify(trace.result, null, 2)}</pre></details>)}</div>}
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
        <section className="local-note"><div className="local-note-mark">tg.</div><p><strong>Good choices, thoughtfully made.</strong><br />Every pick respects your food profile.</p></section>
      </aside>
    </main>

    {selected && <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setSelected(null); }}><section className="menu-modal" role="dialog" aria-modal="true" aria-labelledby="menu-title"><div className="modal-topline"><div><p className="section-overline">{selected.cuisine} · {selected.eta_minutes} MIN AWAY</p><h2 id="menu-title">{selected.name}</h2><p className="modal-description">{selected.description}</p></div><button className="close-button" onClick={() => setSelected(null)} aria-label="Close menu"><X size={19} /></button></div><div className="menu-list">{menu.map(dish => <article className={`dish-row ${!dish.available ? 'unavailable' : ''}`} key={dish.id}><div className={`diet-marker ${dish.veg_type === 'nonveg' ? 'nonveg' : ''}`}>{dish.veg_type === 'egg' ? 'E' : dish.veg_type === 'veg' ? 'V' : 'N'}</div><div className="dish-details"><h3>{dish.name}</h3><p>{dish.jain_friendly ? 'Jain friendly' : dish.diet_tag} <i>·</i> spice {dish.spice_level}/5 <i>·</i> {dish.prep_minutes} min</p>{dish.allergens?.length > 0 && <span className="allergen-note">Contains {dish.allergens.join(', ')}</span>}{dish.guardrail_reason && <span className="blocked-reason"><ShieldCheck size={12} />{dish.guardrail_reason}</span>}</div><div className="dish-buy"><strong>{money(dish.price)}</strong><button disabled={!dish.available || busy || !selected.is_open} onClick={() => addDish(dish)} aria-label={`Add ${dish.name} to bag`}>{dish.available && selected.is_open ? <Plus size={16} /> : <X size={15} />}</button></div></article>)}</div><div className="modal-bottom"><span><ShieldCheck size={14} /> Safe choices are checked before they reach your bag.</span><button onClick={() => setSelected(null)}>Done <Check size={15} /></button></div></section></div>}

    {authOpen && <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setAuthOpen(false); }}><section className="auth-modal" role="dialog" aria-modal="true" aria-labelledby="auth-title"><button className="close-button auth-close" onClick={() => setAuthOpen(false)} aria-label="Close profile"><X size={19} /></button><p className="section-overline">YOUR TABLE, YOUR RULES</p><h2 id="auth-title">{profileMode ? 'Your food profile.' : authMode === 'signup' ? 'Make it yours.' : 'Welcome back.'}</h2><p className="auth-intro">Save your food preferences for a more thoughtful shortlist.</p>{!profileMode && <div className="auth-tabs"><button className={authMode === 'signup' ? 'active' : ''} onClick={() => setAuthMode('signup')}>Create account</button><button className={authMode === 'login' ? 'active' : ''} onClick={() => setAuthMode('login')}>Sign in</button></div>}<form onSubmit={profileMode ? saveProfile : submitAuth} className="auth-form">{!profileMode && <><label>Email<input type="email" required autoComplete="email" value={auth.email} onChange={event => setAuth({ ...auth, email: event.target.value })} /></label><label>Password<input type="password" required minLength={authMode === 'signup' ? 8 : undefined} autoComplete={authMode === 'signup' ? 'new-password' : 'current-password'} value={auth.password} onChange={event => setAuth({ ...auth, password: event.target.value })} /></label></>}<label>Delivery city<select value={profile.city} onChange={event => setProfile({ ...profile, city: event.target.value, address: '' })}>{CITIES.map(city => <option key={city}>{city}</option>)}</select></label><label>Delivery address<input required maxLength={300} placeholder={`Street or neighbourhood in ${profile.city}`} value={profile.address || ''} onChange={event => setProfile({ ...profile, address: event.target.value })} /></label><label>Diet<select value={profile.diet} onChange={event => setProfile({ ...profile, diet: event.target.value })}><option value="veg">Vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option><option value="nonveg">No diet restriction</option></select></label><label>Allergens to avoid<input placeholder="e.g. peanut, dairy" value={profile.allergens.join(', ')} onChange={event => setProfile({ ...profile, allergens: event.target.value.split(',').map(x => x.trim()).filter(Boolean) })} /></label><label>Usual budget<input type="number" min="0" value={profile.budget} onChange={event => setProfile({ ...profile, budget: Number(event.target.value) })} /></label><button className="checkout-button" disabled={busy}>{profileMode ? 'Save preferences' : authMode === 'signup' ? 'Create my profile' : 'Sign in'} <ArrowRight size={16} /></button></form><p className="auth-privacy"><ShieldCheck size={13} /> Allergy and diet checks are enforced by the ordering service.</p></section></div>}

    {notice && <div className="toast" role="status"><Check size={15} />{notice}<button onClick={() => setNotice('')} aria-label="Dismiss"><X size={14} /></button></div>}
    <footer className="site-footer"><span>© Twiggy Genie</span><span>Good food, with your preferences in mind.</span><button onClick={async () => { try { await request('/api/auth/logout', { method: 'POST' }); } catch {} setToken(''); setCart({ items: [], total: 0 }); setNotice('Signed out'); }}>Sign out</button></footer>
  </div>;
}

createRoot(document.getElementById('root')).render(<App />);
