#!/usr/bin/env python3
"""Test recommendations across all time slots to verify weather-based logic."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from main import suggestion_for_context

user = {
    'id': 'test_user',
    'city': 'Bengaluru',
    'diet': 'nonveg',
    'allergens': [],
    'budget': 500,
    'lat': 12.9716,
    'lng': 77.5946
}

# Test different times
test_times = [
    ("🌅 Breakfast", 7, 30),     # 7:30 AM
    ("☀️  Lunch", 12, 30),        # 12:30 PM
    ("🥤 Snacks", 17, 0),        # 5:00 PM
    ("🌙 Dinner", 19, 30),       # 7:30 PM
    ("🌃 Late Night", 22, 30),   # 10:30 PM
]

print("=" * 70)
print("WEATHER-BASED RECOMMENDATIONS ACROSS TIME SLOTS")
print("=" * 70)

for label, hour, minute in test_times:
    # Mock the current time
    mock_time = datetime.now(timezone.utc).replace(hour=hour, minute=minute, second=0)
    
    with patch('main.now_ts') as mock_now:
        # Set mock time (adjusted for IST which is UTC+5:30)
        mock_now.return_value = (mock_time.timestamp() - 330*60)  # Subtract 5:30 hours
        
        suggestion = suggestion_for_context(user)
        pick = suggestion['suggestion']
        time_ctx = suggestion['time']
        weather = suggestion['weather']
        
        if pick:
            dish_name = pick['dish']['name']
            rest_name = pick['restaurant']['name']
            print(f"\n{label} ({time_ctx['label']})")
            print(f"  Time Slot: {time_ctx['slot']}")
            print(f"  Weather: {weather['condition']}, {weather['temperature_c']}°C")
            print(f"  💡 Recommendation: {dish_name}")
            print(f"     from {rest_name} (₹{pick['dish']['price']})")
        else:
            print(f"\n{label} - No recommendation available")

print("\n" + "=" * 70)
