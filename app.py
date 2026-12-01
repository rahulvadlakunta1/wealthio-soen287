"""Wealthio: see the date you become financially free.

Run locally (see README.md):
    export SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
    python app.py

Layout of this file:
    1. configuration
    2. security checks that run on every request
    3. login helpers
    4. page routes (HTML)
    5. API routes (JSON): sign-up/login/profile (5), then accounts and income (5b)
    6. error handlers
"""
# Standard library (comes with Python, nothing to install)
import os        # file paths and environment variables (SECRET_KEY, PORT, ...)
import time      # timestamps for the rate limits
import uuid      # random unique ids for users and records
from datetime import datetime, timedelta, timezone  # created_at / updated_at, session lifetime
from functools import wraps                         # keeps a view's name when a decorator wraps it
from urllib.parse import urlparse                   # splits the Origin header to read its host

# Flask (the only package in requirements.txt)
#   Flask              the web application object
#   jsonify            turns a dict into a JSON response
#   redirect           sends the browser to another URL
#   request            the incoming request: body, headers, method, path
#   send_from_directory serves an HTML file from pages/
#   session            the signed login cookie
from flask import Flask, jsonify, redirect, request, send_from_directory, session

# Werkzeug is installed with Flask. These hash a password and check a password
# against a stored hash (scrypt, salted).
from werkzeug.security import check_password_hash, generate_password_hash

# This project's own modules
import storage     # reading and writing the JSON files in data/
import validation  # server-side checks for every request body

BASE_DIR = os.path.dirname(os.path.abspath(__file__))  # the folder this file is in
PAGES_DIR = os.path.join(BASE_DIR, "pages")            # where the HTML pages live
MAX_RECORDS_PER_USER = 100  # per user, for accounts and for income sources

# ---------------------------------------------------------------- 1. config

app = Flask(__name__)  # the application; every @app.route below is registered on it

secret = os.environ.get("SECRET_KEY")
if not secret:
    # The secret signs the session cookie. A secret written in the code would
    # be public on GitHub, and anyone who knows it can forge a login cookie
    # for any user. So it must come from the environment, and the app refuses
    # to start without one.
    raise RuntimeError("Set the SECRET_KEY environment variable (see README.md).")

app.config.update(
    SECRET_KEY=secret,  # signs the session cookie
    DATA_DIR=os.environ.get("DATA_DIR", os.path.join(BASE_DIR, "data")),  # where the JSON files go
    # The session cookie: JavaScript can't read it (HttpOnly), and the browser
    # doesn't send it on requests started by other websites (SameSite=Lax).
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Only over HTTPS once deployed. Locally (http://) it must be off or the
    # browser would never send the cookie back.
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),  # stay logged in for a week
    MAX_CONTENT_LENGTH=16 * 1024,  # no request body bigger than 16 KB
)

if os.environ.get("TRUST_PROXY") == "1":
    # Once deployed (PythonAnywhere, Render...), every request reaches Flask
    # through the host's proxy, so request.remote_addr is the PROXY's address
    # for every visitor. The login rate limit below would then count all users
    # as one IP and lock everyone out together. ProxyFix reads the visitor's
    # real IP from the X-Forwarded-For header the proxy adds, trusting exactly
    # one proxy hop. It stays OFF locally: with no proxy in front, a client
    # could fake that header to dodge the rate limit.
    from werkzeug.middleware.proxy_fix import ProxyFix

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)


def data_dir():
    # A function rather than a constant so the tests can point DATA_DIR at a
    # temporary folder.
    return app.config["DATA_DIR"]


def now_iso():
    # Current time in UTC as text, e.g. "2026-11-23T15:00:00+00:00".
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------- 2. checks on every request


@app.before_request
def reject_cross_site_writes():
    """Block cross-site request forgery (CSRF) on the API.

    CSRF: a malicious site makes the visitor's browser send a request to
    Wealthio, and the browser attaches the Wealthio login cookie. Three layers
    stop that here:
      - SameSite=Lax (config above): the cookie isn't sent on cross-site POSTs.
      - Every write must be JSON. A plain HTML form on another site can't send
        Content-Type: application/json, and a script on another site would need
        CORS permission that this server never gives.
      - If the browser says where the request came from (Origin header), it
        must be this site.
    """
    # Pages and reads (GET) change nothing, so only API writes are checked.
    if not request.path.startswith("/api/") or request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    if request.mimetype != "application/json":
        return jsonify(error="Requests must be JSON."), 415
    origin = request.headers.get("Origin")  # e.g. "http://localhost:5000"
    if origin and urlparse(origin).netloc != request.host:
        return jsonify(error="Cross-site request blocked."), 403
    return None  # None = carry on to the route; returning a response stops here


@app.after_request  # runs on every response just before it's sent
def security_headers(response):
    # Content-Security-Policy: the browser may only run scripts, styles and
    # images that come from this site. Even if an attacker got HTML into a
    # page, an injected <script> or onclick="..." would not run.
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"  # don't guess file types
    response.headers["X-Frame-Options"] = "DENY"  # can't be framed (clickjacking)
    response.headers["Referrer-Policy"] = "same-origin"
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"  # financial data: never cache
    return response


# Rate limits per IP address, kept in memory (they reset when the server
# restarts, which is acceptable here):
#   - failed logins: slows down password guessing
#   - new accounts:  stops a script from creating thousands of accounts
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 10
REGISTER_WINDOW_SECONDS = 60 * 60
REGISTER_MAX_PER_IP = 10
failed_logins = {}  # ip -> timestamps of recent failed logins
new_accounts = {}   # ip -> timestamps of recent sign-ups


def recent(store, ip, window):
    """Timestamps for this IP inside the window. Older ones are dropped, and an
    IP with nothing recent is removed, so the dict can't grow forever."""
    cutoff = time.time() - window
    kept = [t for t in store.get(ip, []) if t > cutoff]
    if kept:
        store[ip] = kept
    else:
        store.pop(ip, None)
    return kept


def too_many_failures(ip):
    # True once this IP has LOGIN_MAX_FAILURES failed logins in the window.
    return len(recent(failed_logins, ip, LOGIN_WINDOW_SECONDS)) >= LOGIN_MAX_FAILURES


def record_failure(ip):
    # Add "now" to this IP's list of failed logins (creating the list if needed).
    failed_logins.setdefault(ip, []).append(time.time())


# ------------------------------------------------------ 3. login helpers


def current_user():
    """The logged-in user's record, or None.

    The session cookie only holds the user's id. It is signed with SECRET_KEY,
    so it can't be edited to hold someone else's id without breaking the
    signature, which Flask checks on every request.
    """
    user_id = session.get("user_id")  # set by register() and login()
    if not user_id:
        return None  # no cookie, or logged out
    for user in storage.read_all(data_dir(), "users"):
        if user["id"] == user_id:
            # The cookie also carries the session version it was issued with.
            # Logging out raises the user's version, so every older copy of
            # the cookie (another device, a stolen copy) stops working here.
            if session.get("sv") != user.get("session_version", 0):
                session.clear()
                return None
            return user
    session.clear()  # cookie points at a user that no longer exists
    return None


def start_session(user):
    """Log this user in: a fresh cookie with their id and session version.

    clear() first so nothing from an older session carries over (this also
    stops session fixation); permanent = keep it for PERMANENT_SESSION_LIFETIME.
    """
    session.clear()
    session["user_id"] = user["id"]
    session["sv"] = user.get("session_version", 0)
    session.permanent = True


def api_login_required(view):
    """For API routes: 401 JSON when not logged in.

    Used as a decorator: putting @api_login_required above a route replaces it
    with wrapper(), which runs this check first and then calls the route with
    the logged-in user as its first argument.
    """

    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            return jsonify(error="Please log in."), 401  # the route never runs
        return view(user, *args, **kwargs)  # the route receives the user

    return wrapper


def page_login_required(view):
    """For pages: send the visitor to the login page when not logged in."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            return redirect("/login")
        return view(*args, **kwargs)

    return wrapper


def public_user(user):
    """What the browser is allowed to see about a user (never the hash)."""
    return {"name": user["name"], "email": user["email"], "profile": user["profile"]}


def json_body():
    # silent=True: a missing or broken JSON body gives None instead of an
    # error page, and validation turns None into a clean 400.
    return request.get_json(silent=True)


# ------------------------------------------------------- 4. page routes


# The pages are plain HTML files with no user data in them. Each page's
# JavaScript fetches what it needs from the /api/... routes after it loads.
# (CSS and JS under /static/ are served by Flask automatically.)


def page(filename):
    return send_from_directory(PAGES_DIR, filename)


@app.route("/")  # public landing page with the calculator
def home():
    return page("index.html")


@app.route("/register")
def register_page():
    if current_user():
        return redirect("/dashboard")  # already logged in
    return page("register.html")


@app.route("/login")
def login_page():
    if current_user():
        return redirect("/dashboard")  # already logged in
    return page("login.html")


@app.route("/dashboard")
@page_login_required  # logged-out visitors are sent to /login
def dashboard_page():
    return page("dashboard.html")


# ------------------------------- 5. API: sign-up, login, logout, profile


@app.route("/api/register", methods=["POST"])
def register():
    ip = request.remote_addr or "unknown"  # the visitor's IP address
    if len(recent(new_accounts, ip, REGISTER_WINDOW_SECONDS)) >= REGISTER_MAX_PER_IP:
        return jsonify(error="Too many new accounts from this network. Try again later."), 429

    clean, errors = validation.registration(json_body())
    if errors:
        return jsonify(errors=errors), 400  # the page shows each message next to its field

    user = {
        "id": str(uuid.uuid4()),  # random id, e.g. "3f1c9a2e-..."
        "name": clean["name"],
        "email": clean["email"],
        # Only a salted hash is stored. Werkzeug uses scrypt, which is slow on
        # purpose, so a stolen users.json can't be cracked quickly.
        "password_hash": generate_password_hash(clean["password"]),
        "profile": {"age": None, "monthly_spending": None},  # filled in on the dashboard
        "session_version": 0,  # raised on logout to invalidate old cookies
        "created_at": now_iso(),
    }
    with storage.update(data_dir(), "users") as users:
        # Checked inside the lock, so two sign-ups with the same email
        # at the same moment can't both get through.
        if any(u["email"] == user["email"] for u in users):
            return jsonify(errors={"email": "An account with this email already exists."}), 409
        users.append(user)
    new_accounts.setdefault(ip, []).append(time.time())  # counts toward the sign-up limit

    start_session(user)  # log the new user straight in
    return jsonify(user=public_user(user)), 201  # 201 Created


# A real hash of a random password. Used when the email doesn't exist so a
# failed login takes the same time either way; otherwise the response time
# would reveal which emails have accounts.
DUMMY_HASH = generate_password_hash(uuid.uuid4().hex)


@app.route("/api/login", methods=["POST"])
def login():
    ip = request.remote_addr or "unknown"
    if too_many_failures(ip):
        return jsonify(error="Too many attempts. Try again in 15 minutes."), 429

    clean, errors = validation.login(json_body())
    if errors:
        return jsonify(errors=errors), 400

    # The user with this email, or None if there isn't one.
    user = next((u for u in storage.read_all(data_dir(), "users") if u["email"] == clean["email"]), None)
    # Hashes the typed password the same way and compares it with the stored
    # hash. Runs even when there's no such user (against DUMMY_HASH).
    password_ok = check_password_hash(user["password_hash"] if user else DUMMY_HASH, clean["password"])
    if user is None or not password_ok:
        record_failure(ip)
        # Same message for "no such email" and "wrong password".
        return jsonify(error="Email or password is incorrect."), 401

    start_session(user)  # correct password: a fresh session for this user
    return jsonify(user=public_user(user))


@app.route("/api/logout", methods=["POST"])
def logout():
    """Log out everywhere.

    The session is a signed cookie stored in the browser, so clearing it here
    only empties THIS browser's copy. A copy taken earlier would still be
    valid for 7 days. Raising the user's session_version makes every cookie
    issued before now fail the check in current_user().
    """
    user = current_user()
    if user is not None:
        with storage.update(data_dir(), "users") as users:
            for u in users:
                if u["id"] == user["id"]:
                    u["session_version"] = u.get("session_version", 0) + 1
    session.clear()  # and empty this browser's cookie
    return jsonify(ok=True)


@app.route("/api/me")
@api_login_required
def me(user):
    # The dashboard calls this on load for the user's name and profile.
    return jsonify(user=public_user(user))


@app.route("/api/profile", methods=["PUT"])
@api_login_required
def update_profile(user):
    # Age and monthly spending (the spending sets the freedom number).
    clean, errors = validation.profile(json_body())
    if errors:
        return jsonify(errors=errors), 400
    with storage.update(data_dir(), "users") as users:
        for u in users:
            if u["id"] == user["id"]:  # only the logged-in user's own record
                u["profile"] = clean
    return jsonify(profile=clean)


# ------------------------------------- 5b. API: accounts and income sources
#
# Accounts and income sources work the same way, so they share the four
# functions below. Each collection is listed in OWNED with its validator.
# <any(accounts, incomes):kind> in the URL only matches those two words, so
# /api/users or /api/anything-else is a normal 404 and never reaches this code.
#
# Per-user isolation: every record stores the id of the user who owns it, and
# every function below filters on the logged-in user's id, which comes from
# the signed session, NEVER from the request. A request for someone else's
# record gets the same 404 as one that doesn't exist, so it doesn't even
# confirm the id is real.

OWNED = {
    # url name: (JSON file, validator, singular for messages, limit per user)
    "accounts": ("accounts", validation.account, "account", MAX_RECORDS_PER_USER),
    "incomes": ("incomes", validation.income, "income source", MAX_RECORDS_PER_USER),
}


def public_record(record):
    """Everything except user_id, which the browser never needs."""
    return {key: value for key, value in record.items() if key != "user_id"}


# READ: GET /api/accounts or /api/incomes -> the logged-in user's records.
@app.route("/api/<any(accounts, incomes):kind>", methods=["GET"])
@api_login_required
def list_records(user, kind):
    file, _, _, _ = OWNED[kind]  # _ = a value from the tuple that isn't needed here
    mine = [r for r in storage.read_all(data_dir(), file) if r["user_id"] == user["id"]]
    return jsonify(items=[public_record(r) for r in mine])


# CREATE: POST /api/accounts or /api/incomes with the new record as JSON.
@app.route("/api/<any(accounts, incomes):kind>", methods=["POST"])
@api_login_required
def create_record(user, kind):
    file, validate, label, limit = OWNED[kind]
    clean, errors = validate(json_body())  # validation.account or validation.income
    if errors:
        return jsonify(errors=errors), 400
    record = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],  # the owner comes from the session, not the request
        **clean,  # copies in the validated fields (name, balance, ...)
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    with storage.update(data_dir(), file) as records:
        # How many this user already has (not everyone's records).
        if sum(1 for r in records if r["user_id"] == user["id"]) >= limit:
            return jsonify(error=f"You can have up to {limit} of these."), 400
        records.append(record)  # saved to the file when the with-block ends
    return jsonify(item=public_record(record)), 201


# UPDATE: PUT /api/accounts/<id> or /api/incomes/<id> with the new values.
@app.route("/api/<any(accounts, incomes):kind>/<record_id>", methods=["PUT"])
@api_login_required
def update_record(user, kind, record_id):
    file, validate, label, _ = OWNED[kind]
    clean, errors = validate(json_body())
    if errors:
        return jsonify(errors=errors), 400
    with storage.update(data_dir(), file) as records:
        for record in records:
            # Both must match: the id asked for AND owned by this user.
            if record["id"] == record_id and record["user_id"] == user["id"]:
                record.update(clean)  # overwrite the editable fields only
                record["updated_at"] = now_iso()
                return jsonify(item=public_record(record))
    # No match: doesn't exist, or belongs to someone else. Same answer either way.
    return jsonify(error=f"That {label} wasn't found."), 404


# DELETE: DELETE /api/accounts/<id> or /api/incomes/<id>.
@app.route("/api/<any(accounts, incomes):kind>/<record_id>", methods=["DELETE"])
@api_login_required
def delete_record(user, kind, record_id):
    file, _, label, _ = OWNED[kind]
    with storage.update(data_dir(), file) as records:
        for i, record in enumerate(records):  # i = position in the list
            if record["id"] == record_id and record["user_id"] == user["id"]:
                del records[i]
                return jsonify(ok=True)
    return jsonify(error=f"That {label} wasn't found."), 404


# ------------------------------------------------------ 6. error handlers
# The app must never crash or show a stack trace on bad input: every error
# becomes a short message, JSON for the API and a page for everything else.


def wants_json():
    # API calls get JSON errors; page visits get an HTML page.
    return request.path.startswith("/api/")


@app.errorhandler(404)  # unknown URL
def not_found(error):
    if wants_json():
        return jsonify(error="Not found."), 404
    return send_from_directory(PAGES_DIR, "404.html"), 404


@app.errorhandler(405)  # right URL, wrong method (e.g. GET on /api/login)
def method_not_allowed(error):
    return jsonify(error="Method not allowed."), 405


@app.errorhandler(413)  # body over MAX_CONTENT_LENGTH
def too_large(error):
    return jsonify(error="Request is too large."), 413


@app.errorhandler(500)  # an unexpected crash; the details go to the server log only
def server_error(error):
    return jsonify(error="Something went wrong. Please try again."), 500


# Only true when this file is run directly (python app.py), not when a host
# like PythonAnywhere imports `app` from it.
if __name__ == "__main__":
    # Debug stays OFF unless explicitly turned on: the debugger page lets
    # anyone who can open it run Python code on this machine.
    debug = os.environ.get("FLASK_DEBUG") == "1"
    app.run(port=int(os.environ.get("PORT", "5000")), debug=debug)
