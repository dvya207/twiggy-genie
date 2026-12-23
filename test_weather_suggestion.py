#!/usr/bin/env python3
"""Test weather-based recommendations to debug why same dish is always recommended."""

from dataset import load_restaurants, load_dishes
from main import local_time_context, weather_context, suggestion_for_context, RESTAURANTS, DISHES

# Create a test user
user = {
    'id': 'test_user',
    'city': 'Bengaluru',
    'diet': 'nonveg',
    'allergens': [],
    'budget': 500,
    'lat': 12.9716,
    'lng': 77.5946
}

print("=" * 60)
print("WEATHER-BASED RECOMMENDATION TEST")
print("=" * 60)

# Get suggestion
suggestion = suggestion_for_context(user)
time_ctx = suggestion['time']
weather = suggestion['weather']
pick = suggestion['suggestion']

print(f"\n📍 City: {user['city']}")
print(f"🕐 Time Slot: {time_ctx['slot']} ({time_ctx['label']})")
print(f"🌤️  Weather: {weather['condition']}, {weather['temperature_c']}°C")
print(f"☁️  Description: {weather['summary']}")

if pick:
    print(f"\n✅ Recommended Dish: {pick['dish']['name']}")
    print(f"🏪 Restaurant: {pick['restaurant']['name']}")
    print(f"💰 Price: ₹{pick['dish']['price']}")
    print(f"🌶️  Spice Level: {pick['dish']['spice_level']}/5")
    print(f"🥘 Veg Type: {pick['dish']['veg_type']}")
    print(f"📝 Reason: {pick['reason']}")
else:
    print("\n❌ No recommendation found")

# Debug: Show top 10 dishes by score
print("\n" + "=" * 60)
print("TOP 10 CANDIDATES (DEBUG)")
print("=" * 60)

from main import RESTAURANT_BY_ID, DISH_BY_ID, compatibility_issue

slot = time_ctx["slot"]
condition = weather["condition"]
open_restaurants = {r["id"] for r in RESTAURANTS if r["city"] == user["city"] and r["is_open"]}
candidates = [d for d in DISHES if d["restaurant_id"] in open_restaurants and not compatibility_issue(user, d)]

def score(d):
    name = d["name"].casefold()
    s = 0
    time_score = 0
    weather_score = 0
    
    if slot == "breakfast":
        breakfast_items = ["idli", "dosa", "poha", "upma", "pongal", "paratha", "omelette", "egg", "uttapam", "appam", "dhokla", "bread", "toast", "juice", "smoothie", "milk"]
        time_score = 10 if any(k in name for k in breakfast_items) else 0
    elif slot == "lunch":
        lunch_items = ["thali", "rice", "biryani", "dal", "curry", "meal", "khichdi", "sambar", "rasam", "pulao", "pilaf"]
        time_score = 10 if any(k in name for k in lunch_items) else 0
    elif slot == "snacks":
        snack_items = ["chaat", "pakora", "roll", "sandwich", "fries", "momos", "samosa", "cutlet", "spring roll", "spring rolls", "chat", "vada", "fritter", "chip", "chips"]
        time_score = 10 if any(k in name for k in snack_items) else 0
    elif slot == "dinner":
        dinner_items = ["biryani", "curry", "noodle", "rice", "paneer", "chicken", "fish", "roti", "tandoor", "kebab", "gravy", "masala"]
        time_score = 10 if any(k in name for k in dinner_items) else 0
    elif slot == "late_night":
        late_items = ["soup", "noodle", "roll", "sandwich", "rice", "maggi", "momo", "wrap"]
        time_score = 10 if any(k in name for k in late_items) else 0
    
    if condition in {"humid", "warm", "coastal"}:
        cool_items = ["salad", "juice", "lassi", "curd", "raita", "lemon", "coconut", "buttermilk", "smoothie", "iced", "cold", "cool", "fresh"]
        weather_score = 5 if any(k in name for k in cool_items) else 0
    elif condition in {"dry", "pleasant"}:
        warm_items = ["soup", "tea", "coffee", "biryani", "curry", "pakora", "samosa", "dal", "khichdi", "bread", "noodle"]
        weather_score = 3 if any(k in name for k in warm_items) else 0
    elif condition == "mild":
        weather_score = 1
    
    budget_score = 1 if d["price"] <= max(250, int(user.get("budget") or 500)) else -2
    spice_score = 1 if 2 <= d.get("spice_level", 2) <= 3 else 0
    
    total_score = time_score + weather_score + budget_score + spice_score
    return (-total_score, d["price"], d["prep_minutes"], hash(d["id"] + user["id"]) % 1000)

scored_candidates = [(d, score(d)) for d in candidates]
scored_candidates.sort(key=lambda x: x[1])

for i, (dish, scoring) in enumerate(scored_candidates[:10]):
    total_score = -scoring[0]
    rest = RESTAURANT_BY_ID.get(dish["restaurant_id"], {})
    print(f"\n{i+1}. {dish['name']} (Score: {total_score})")
    print(f"   Restaurant: {rest.get('name', 'Unknown')}")
    print(f"   Price: ₹{dish['price']}")
    print(f"   Spice: {dish.get('spice_level', 0)}/5")
    print(f"   Sort Key: {scoring}")
