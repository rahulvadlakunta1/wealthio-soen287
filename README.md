# Wealthio

See the date you become financially free.

Most money apps show where last month went. Wealthio looks forward: you enter your accounts, your income and
what you spend, and it shows your net worth today, where it's heading year by year, when you'd reach each
milestone ($100K, $250K, $500K, $1M), and the age at which your investments could cover your spending (your
**freedom date**). Change a number and everything moves as you type.

SOEN 287 (Web Programming), Fall 2026 course project.

- **Team:** Rahul Vadlakunta (individual project)
- **Report:** [`docs/Wealthio-Report.pdf`](docs/Wealthio-Report.pdf)
- **Demo slides:** [`docs/Wealthio-Demo-Slides.pdf`](docs/Wealthio-Demo-Slides.pdf)

## Features

| Course requirement | Where it is |
|---|---|
| Public page, no login needed | `/`: landing page with a live freedom-date calculator |
| Registration and login | `/register`, `/login` → `POST /api/register`, `POST /api/login` |
| Hashed passwords | `generate_password_hash` (scrypt) in `app.py`; only the hash is stored |
| Authenticated dashboard with CRUD | `/dashboard`: create, read, update and delete your **accounts** and your **income sources**; edit your profile |
| Per-user data isolation | every account and income record stores `user_id`; every query filters on the id from the signed session |
| Dynamic client-side JavaScript | net worth, freedom date and milestone curve recalculated live while typing; cash flow (income − spending, savings rate); search/filter and running total; live form errors |
| Server-side validation of every form | `validation.py`, called by every API route |
| JSON file persistence | `storage.py` → `data/users.json`, `data/accounts.json`, `data/incomes.json` |
| Session-based authentication | Flask's signed session cookie (HttpOnly, SameSite=Lax) with a per-user session version, so logging out kills every copy of the cookie |

Security extras: CSRF protection on the API, a Content-Security-Policy header, login rate limiting, the same
error for "no such email" and "wrong password", and no stack traces shown to users.

## Tech stack

- **Back end:** Python 3 + Flask 3 (the only third-party package; see `requirements.txt`)
- **Front end:** semantic HTML5, one responsive CSS file, plain JavaScript (no frameworks or libraries)
- **Data:** JSON files in `data/` (not committed to Git)
- **Tests:** Python's built-in `unittest` with Flask's test client

## Run it locally

You need Python 3.10 or newer.

```bash
git clone https://github.com/rahulvadlakunta1/wealthio-soen287.git
cd wealthio-soen287
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# The session secret comes from the environment, never from the code.
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
#   Windows PowerShell: $env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"

python app.py
```

Open http://localhost:5000. The app refuses to start without `SECRET_KEY`.

**On a Mac**, port 5000 is usually taken by AirPlay Receiver (the page shows "403 Forbidden").
Start the app on another port instead: `PORT=5001 python app.py`, then open http://localhost:5001.

Optional environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `5000` | port for `python app.py` |
| `DATA_DIR` | `./data` | where the JSON files are written |
| `COOKIE_SECURE` | off | set to `1` when the site is served over HTTPS |
| `FLASK_DEBUG` | off | set to `1` only on your own machine; never in production |

## Run the tests

Server (Python, 27 tests):

```bash
python -m unittest discover tests
```

Projection maths (JavaScript, 14 tests): open `tests/projection.test.html` in a browser. The page runs every
check on load and shows PASS or FAIL for each.

The server tests cover registration, login and logout (including a copied cookie being dead after logout), password hashing, the full account and income CRUD, per-user
isolation (user B can't read, change or delete user A's accounts or income), invalid and garbage input, CSRF checks, security
headers, and the login and sign-up rate limits. The projection tests cover the true-CAGR monthly rate, the
$500/month → $1,235,771 reference value, the freedom date and milestones (including "already reached" and
"never reached"), a 0% and a negative return, and cash/debt never growing.

## Deploy

See [DEPLOY.md](DEPLOY.md) (PythonAnywhere, free tier; it keeps the JSON files between requests). In production set
`COOKIE_SECURE=1` and `TRUST_PROXY=1` (the guide does this).

## Changes since the proposal

- **Back end: Python + Flask instead of Node.js.** The proposal said "a JavaScript server-side back end". The course
  allows either Node.js or Flask, and the course material I had covers Flask, so I built the server in Flask to stay
  within it. Everything else in the proposal's architecture is unchanged: public landing page, session login with
  hashed passwords, a dashboard with CRUD on accounts and income, per-user isolation, server-side and browser
  validation, JSON persistence, and the live projection (net worth, freedom date and milestone curve).
- **Freedom number** is 25 × a year of spending, entered on the dashboard; **income** is a list of sources
  (salary, side job...), each with full create/read/update/delete, as the proposal describes.

## Project layout

```
app.py            routes, login checks, security headers, error handlers
storage.py        JSON-file storage (lock per file + atomic replace)
validation.py     server-side validation for every request body
pages/            HTML pages (landing, login, register, dashboard, 404)
static/css/       style.css
static/js/        projection.js (the maths), chart.js, common.js, landing.js, auth.js, dashboard.js
tests/            test_app.py (server, unittest) + projection.test.html (projection maths, open in a browser)
DEPLOY.md         step-by-step PythonAnywhere deployment
docs/             ARCHITECTURE.md (diagram, data model, security review), the PDF report and demo slides, DEMO.md
data/             runtime JSON files (git-ignored)
```

## How the numbers work

- The yearly return is a true annual rate: the monthly rate is `(1 + r)^(1/12) - 1`, not `r / 12`
  (which would quietly compound to more than the stated rate).
- Deposits are added at the end of each month.
- Cash and debt count toward net worth at face value and never grow.
- Freedom number = 25 × a year of spending (the "4% rule"). The freedom date is the first month the
  invested accounts (savings, investments, retirement) reach it.
- Milestones are the first month your projected net worth reaches $100K, $250K, $500K and $1M.
- Cash flow: total income (all income sources, after tax) minus monthly spending. The dashboard compares
  that with what your accounts are set to receive each month.
- Check: $500 a month for 40 years at 7% → about $1,235,771.

Illustration only, not financial advice.
