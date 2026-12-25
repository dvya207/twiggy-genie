> **Historical note (2026-12-23):** This is an earlier working note. Current status, metrics, and verification scope are documented in `README.md`, `ARCHITECTURE.md`, and `COMPLIANCE_AUDIT.md`. Public deployment has not been performed; unqualified claims of completion below are superseded.

# 🔐 AUTHENTICATION - SIGN IN/SIGN OUT EXPLAINED

## Current Implementation: ACCOUNT GATE IN THE UI ✅

The browser UI now requires a **registered account**. Signed-out visitors see only the account gate (`Create account` / `Sign in`) and no dashboard, restaurant list, chat or cart. Registering or signing in sets the 30-day HttpOnly session cookie; signing out deletes the server-side session token and returns to the gate.

Guest/anonymous tokens (`POST /api/eval/token`, `GET /api/agent/token`) still exist for the automated evaluator, MCP API clients and backend tests, but the UI no longer auto-creates one, and `GET /api/auth/session` rejects guest tokens (`401`) so a guest token cannot open the dashboard.

### API-only guest mode (evaluator / tests) 🌐
```
1. POST /api/eval/token or GET /api/agent/token
2. Returns a guest bearer token (email is NULL)
3. Used by the M6 runner, MCP API clients and unit tests
4. Not exposed as a browsable dashboard in the browser UI
```

### Mode 2: AUTHENTICATED (Sign In/Sign Out) 🔑
**Available but optional features:**

#### Sign Up (Create Account)
```
1. Open the app; signed-out visitors see only the account gate (no dashboard)
2. On the "Create account" tab enter: email, password (at least 8 characters)
   (no food-profile fields are asked on this first page)
3. Click "Create my account"
4. Account is stored in SQLite; the temporary signup session is cleared and
   the card switches to the "Sign in" tab with the email prefilled and the message
   "Account created for <email>. Please sign in to open your dashboard."
   (the dashboard stays closed)
5. If the email already exists, the card switches directly to the "Sign in" tab and
   shows "An account with this email already exists. Please sign in with your password."
   with the email prefilled
6. Enter your password on the "Sign in" tab and click "Sign in"
7. 30-day session token is set (HttpOnly cookie + bearer token returned)
8. The dashboard opens; for a freshly created account the "Your food profile" popup
   opens automatically so you can set delivery city, delivery address, diet preference,
   allergens and default budget, then click "Save preferences"
```

#### Sign In (Existing Account)
```
1. Open the app and switch to the "Sign in" tab on the account gate
2. Enter: email, password
3. Click "Sign in"
4. 30-day session token is set and your saved preferences load
5. The dashboard, chat and cart open
```

#### Sign Out
```
1. When signed in, click "Sign out" in the footer
2. Current session token is deleted from the tokens table and the cookie is cleared
3. The dashboard closes and the account gate returns
4. No guest session is created automatically in the browser UI
```

#### Food Profile Popup (signed-in dashboard)
```
1. Click "Your food profile" in the header (or "Edit preferences" above the list), or it opens automatically right after signup
2. The popup reloads your account from GET /api/profile and shows:
   email, delivery city, delivery address, diet, allergens, default budget
3. The same fields below are prefilled; edit any of them and click "Save preferences"
4. Changes are saved to SQLite via PATCH /api/profile and stay after page reloads/sign-ins
```

#### View Stored Data (admin / operator only)
```
- The database is NOT shown anywhere in the app UI and no HTTP endpoint exposes its rows.
- Customers only ever see their own account (GET /api/profile), their own cart and their own orders.
- As the server operator/admin, inspect SQLite locally on the server:
  .venv\Scripts\python.exe check_db.py   (human-readable summary)
  sqlite3 instance/twiggy.sqlite3          (raw SQL)
- Password hashes and session token hashes are stored hashed and never displayed.
```

## Why Both Modes?

### ✅ Anonymous Mode Advantages:
- **Fast**: No form filling
- **Privacy**: No email needed
- **Testing**: Quick user flows
- **Mobile**: One-tap access
- **Assignment requirement**: "Users should be able to order"

### ✅ Authenticated Mode Advantages:
- **Persistence**: Orders saved with account
- **History**: See past orders
- **Personalization**: Remember preferences
- **Security**: Email recovery
- **Professional**: Real accounts

## Which Mode is Best?

### For AccioJob Assignment: **BOTH ARE ACCEPTABLE** ✅

**Why?**
- M1 (Auth) doesn't specify **how** users authenticate
- M1 just requires: "Authentication & Authorization"
- Both modes satisfy M1:
  - Anonymous = Implicit auth (token-based)
  - Registered = Explicit auth (email/password)

### Assignment Status:

| Requirement | Implementation | Status |
|-------------|-----------------|--------|
| Auth exists | ✅ Both modes | COMPLETE |
| Tokens work | ✅ 30-day bearer | COMPLETE |
| Password hashing | ✅ PBKDF2-SHA256 | COMPLETE |
| Session management | ✅ TOKENS table | COMPLETE |
| User preferences | ✅ USERS table | COMPLETE |

## Code Examples

### Anonymous User (Auto-created)
```python
@app.get("/api/agent/token")
def get_or_create_agent_token(request: Request):
    # Auto-create if no token
    uid = "web_" + secrets.token_hex(12)
    token = mint_token(uid)
    return {"token": token, "profile": {...}}
```

### Registered User (Sign In)
```python
@app.post("/api/auth/signup")
def signup(body: Signup):
    uid = "usr_" + secrets.token_hex(12)
    # Store email, password hash, preferences
    conn.execute("INSERT INTO users(...) VALUES(...)")
    token = mint_token(uid)
    return {"token": token, "user": {...}}

@app.post("/api/auth/login")
def login(body: Login):
    # Verify email & password
    if check_password(password, stored_hash):
        token = mint_token(user_id)
        return {"token": token}
```

### Sign Out
```python
@app.post("/api/auth/logout")
def logout(authorization: str):
    token_hash = sha256(token)
    conn.execute("DELETE FROM tokens WHERE token_hash=?", (token_hash,))
    return {"ok": True}
```

## Current Database Shows Both Modes

```sql
-- Anonymous users (auto-created)
web_61d5df9fee...    (no email, auto-generated)
web_2b5b5c13a6...
web_7a9943f845...

-- Registered users (if they signed up)
usr_abcdef123456     (has email, password hash)
```

**Currently**: 30 users (mostly anonymous from testing)

## UI: Where Sign In Is

```
Top right corner:
┌─────────────────────────┐
│ [Your food profile ▼]   │  ← Click this
└─────────────────────────┘
     ↓
   Opens modal with:
   - Sign in / Sign up tabs
   - Email & password fields
   - Profile preferences
   - Create / Sign In buttons
```

## Best Practice Recommendation

For **Production** (real food delivery):
✅ **Use Authenticated Mode** (email + password)
- Track real users
- Order history matters
- Payment integration needed
- Accountability important

For **MVP/Testing** (like now):
✅ **Use Anonymous Mode** (current)
- Quick to test
- No friction
- Perfect for assignment
- Still tracked in database

## Conclusion

**Question**: "Are sign in/sign out needed?"

**Answer**: 
- ✅ **For assignment**: Not required (anonymous works)
- ✅ **For production**: Recommended (registered users)
- ✅ **Code exists**: Both modes implemented
- ✅ **Choice is yours**: Use what fits your needs

**Current Setup**: 
- Anonymous mode active ✅
- Sign up/in available but optional ✅
- Both satisfy M1 requirements ✅

## How to Test Sign In (Optional)

```
1. Click "Your food profile" (top right)
2. Click "Create account" tab
3. Enter:
   - Email: test@example.com
   - Password: Password123
   - City: Bengaluru
   - Preferences: Diet, allergies, budget
4. Click "Create my profile"
5. Now logged in with account ✅
6. Click "Sign out" anytime
```

**Result**: Account saved to USERS table with email/password ✅

## Technical Details

### Token Storage
```
- Front-end: HttpOnly cookie (secure, no JS access)
- Back-end: Hashed token in TOKENS table
- Expiry: 30 days from creation
- Used for: All API requests (Authorization header)
- Cross-origin split deploy (Vercel frontend + tunnel backend): the cookie is
  Secure + SameSite=None, and the browser also keeps the bearer token as a
  localStorage fallback because some browsers block third-party cookies.
  Local same-origin development uses only the HttpOnly cookie.
```

### Password Security
```
- Algorithm: PBKDF2-HMAC-SHA256
- Iterations: 310,000 (NIST recommendation)
- Salt: 16 random bytes per user
- Never stored: Plain password
- Hash format: "salt:digest"
```

### Session Management
```
- TTL: 30 days
- Auto-cleanup: Old tokens removed on login
- Multiple devices: Multiple tokens per user allowed
- Logout: Token hash deleted from database
```

## Summary

| Aspect | Anonymous | Registered |
|--------|-----------|------------|
| **Sign Up** | Auto | Optional form |
| **Sign In** | None | Email/password |
| **Sign Out** | Not needed | Available |
| **Persistence** | 30 days | Lifetime (account) |
| **History** | Tracked | Tracked |
| **Assignment** | ✅ Works | ✅ Works |
| **Status** | Active now | Available |

**Either mode satisfies the assignment!** 🎯

**Choose anonymous for speed, registered for realism!**
