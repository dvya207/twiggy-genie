from datetime import datetime, timezone, timedelta

local = datetime.now(timezone.utc) + timedelta(minutes=330)
hour = local.hour

slots = {
    (5, 11): "breakfast",
    (11, 16): "lunch", 
    (16, 19): "snacks",
    (19, 23): "dinner",
}

slot = "late_night"
for (start, end), s in slots.items():
    if start <= hour < end:
        slot = s
        break

print(f"Current IST Time: {local.strftime('%I:%M %p')}")
print(f"Hour: {hour}")
print(f"Time Slot: {slot}")
print(f"\nNote: This explains why recommendations might seem repetitive.")
print(f"If it's always dinner time, you'll always get dinner-appropriate food!")
