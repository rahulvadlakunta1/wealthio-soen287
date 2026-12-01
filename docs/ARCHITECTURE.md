# Wealthio — architecture, data model, security review

## Overview

Wealthio shows people in their twenties when their investments could cover their spending (the **freedom date**)
and what moves it. A visitor can try the calculator on the public landing page; a registered user keeps their
accounts (cash, savings, investments, retirement, debt) and income sources, and the dashboard projects their net
worth forward live as they type.

## Architecture

```
 Browser                                   Flask server (app.py)                     Disk (data/)
 ────────                                  ─────────────────────                     ────────────
 pages/*.html  ── GET / /login ... ──────▶ page routes ── send_from_directory ──┐
 static/js/*.js                            (dashboard needs a session)          │
   projection.js  (all the maths)                                               │
   chart.js       (SVG chart)              before_request: CSRF checks          │
   dashboard.js   (CRUD + live preview)    after_request:  security headers     │
                                                                                │
   fetch() JSON ──── /api/... ───────────▶ API routes                           │
                                             1. login check (signed session)    │
                                             2. validation.py (every body)      │
                                             3. storage.py (lock + atomic) ─────┴──▶ users.json
                                                                                     accounts.json
                                                                                     incomes.json
```

- **Front end:** semantic HTML pages, one responsive stylesheet, plain JavaScript. Pages hold no user data; the
  dashboard fetches it from the API after loading.
- **Projection:** runs in the browser (`static/js/projection.js`), so the numbers update on every keystroke with no
  server round trip. The server only stores the inputs.
- **Back end:** Flask. Page routes serve HTML; `/api/...` routes speak JSON. Accounts and income sources share four
  generic routes (`/api/<accounts|incomes>` and `/api/<accounts|incomes>/<id>`).
- **Storage:** one JSON file per collection, read and written through `storage.py`.

## Data model

`data/users.json`
```json
[{ "id": "uuid", "name": "Sam", "email": "sam@example.com",
   "password_hash": "scrypt:32768:8:1$...",
   "profile": { "age": 27, "monthly_spending": 3200 },
   "session_version": 0,
   "created_at": "2026-11-23T15:00:00+00:00" }]
```

`data/accounts.json`
```json
[{ "id": "uuid", "user_id": "uuid of the owner", "name": "TFSA", "type": "investment",
   "balance": 18500, "monthly_contribution": 400, "annual_return": 7,
   "created_at": "...", "updated_at": "..." }]
```
`type` is one of `cash`, `savings`, `investment`, `retirement`, `debt`. Cash and debt count at face value and never
grow; the other three compound.

`data/incomes.json`
```json
[{ "id": "uuid", "user_id": "uuid of the owner", "name": "Salary", "monthly_amount": 4200,
   "created_at": "...", "updated_at": "..." }]
```

The `user_id` link is how per-user isolation works: it is set from the session when a record is created and is never
sent to the browser.

## Security self-review

### Where untrusted input enters

| Entry point | What arrives | Handled by |
|---|---|---|
| `POST /api/register`, `/api/login` | name, email, password | `validation.registration` / `validation.login` |
| `PUT /api/profile` | age, monthly spending | `validation.profile` |
| `POST/PUT /api/accounts...` | name, type, balance, monthly, return | `validation.account` |
| `POST/PUT /api/incomes...` | name, monthly amount | `validation.income` |
| URL `<record_id>` | any string | only ever compared to stored ids, never used as a path or query |
| Session cookie | signed user id | Flask verifies the signature (SECRET_KEY) on every request |
| Headers (`Origin`, `Content-Type`, `X-Forwarded-For`) | anything | CSRF check; `X-Forwarded-For` only trusted with `TRUST_PROXY=1` |

### Input validation

Every API route runs its body through `validation.py` before using it. Each validator builds a **new** dict with only
the allowed fields (so a request can't set `user_id` or `id`), trims text, rejects control characters and over-long
strings, and accepts numbers only when finite and in range (`true`, `"12abc"`, `NaN`, infinity and wrong types are
rejected). Bad input gets a 400 with a message per field; it never crashes the server (tested with garbage bodies).

### Cross-site scripting (XSS)

- User text (names of people, accounts, income sources) is always put on the page with `textContent` or
  `createElement`, never `innerHTML`, so `<img src=x onerror=alert(1)>` shows as plain text. Tested in the browser.
- The Content-Security-Policy header only allows scripts from this site, so even injected HTML couldn't run inline
  script.

### Authorization (per-user access)

Every read, update and delete filters on `user_id == the id in the signed session`. The id never comes from the
request. Someone else's record gets the same 404 as a record that doesn't exist.

### One attack specifically defended against: reading another user's records (IDOR)

An insecure direct object reference: user B is logged in and sends `PUT /api/accounts/<user A's account id>` or
`DELETE` to the same URL, hoping the server only checks the id. Here the update and delete loops require
**both** `record["id"] == record_id` **and** `record["user_id"] == user["id"]`, so B gets 404 and A's record is
untouched. `test_user_b_cannot_read_change_or_delete_user_a_accounts` and `test_user_b_cannot_touch_user_a_income`
prove it.

### Other measures

- **Passwords:** salted scrypt hashes (Werkzeug); the plain password is never stored (tested).
- **Login:** the same message and the same work (a dummy hash check) whether the email exists or not; 10 failed
  attempts per IP per 15 minutes, then 429.
- **Sign-up:** 10 new accounts per IP per hour.
- **CSRF:** SameSite=Lax cookie, writes must be JSON, and a foreign `Origin` is rejected (403).
- **Session cookie:** HttpOnly, SameSite=Lax, Secure in production, 7-day lifetime. It carries the user's
  `session_version`; logout raises that number, so every earlier copy of the cookie is rejected
  (`test_logout_kills_a_copied_session_cookie`).
- **Secrets:** `SECRET_KEY` only from the environment; the app refuses to start without it.
- **No debug in production; no stack traces to users** (error handlers return short messages).
- **Storage:** a lock per file stops lost updates; temp-file + atomic replace stops half-written files.

## Limitations and future work

- **Logout signs you out on every device.** That is the price of the session-version fix above; per-device
  sessions would need a server-side session list.
- **One server process.** The file locks work across threads, not across processes; scaling out would need a real
  database.
- **Rate limits live in memory** and reset on restart.
- **No password reset or account deletion** yet.
- **Projections are estimates:** fixed returns, no inflation, taxes or fees (the page says so).
- Future work from the proposal: the AI coaching layer (insights, weekly recap, questions), bank sync, daily
  net-worth history.
