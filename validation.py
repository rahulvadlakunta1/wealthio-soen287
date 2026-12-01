"""Server-side validation for every request body.

The pages check forms in the browser too, but that is only for convenience:
anyone can skip the page and send a request with curl. So every route passes
the request body through one of these functions before using it.

Each function returns a pair (clean, errors):
    clean  -> a new dict holding ONLY the allowed fields, cleaned up
    errors -> {"field": "message shown next to that field"}; empty if valid

Fields that aren't listed are dropped, never copied through. That is what
stops a request from setting a field it shouldn't, e.g. {"user_id": "someone-else"}.
"""
import math  # math.isfinite: rejects NaN and infinity
import re    # regular expressions, for the email and character checks

# A set, so `kind in ACCOUNT_TYPES` is a quick membership test.
ACCOUNT_TYPES = {"cash", "savings", "investment", "retirement", "debt"}

# Something@something.something, with no spaces. Deliberately loose: the
# only real proof an address works is sending it an email.
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")  # newlines, tabs, NUL, ...

# The helpers below start with _ to mark them as internal to this module.
# They write any problem into `errors` and return the cleaned value.


def _text(data, field, errors, max_len):
    """A required text field: trimmed, not empty, not too long."""
    value = data.get(field)  # None if the field is missing
    if not isinstance(value, str) or not value.strip():
        errors[field] = "Required."
        return None
    value = value.strip()  # drop spaces at both ends
    if len(value) > max_len:
        errors[field] = f"Keep it under {max_len} characters."
    elif CONTROL_CHARS.search(value):
        errors[field] = "Contains characters that are not allowed."
    return value


def _number(data, field, errors, low, high, whole=False):
    """Accept a JSON number or a numeric string like "1200.50".

    Rejects true/false (in Python, True is an int), "", "12abc", NaN,
    infinity and anything outside [low, high].
    """
    value = data.get(field)
    if isinstance(value, str):
        try:
            value = float(value.strip())  # "1200.50" -> 1200.5
        except ValueError:
            value = None  # not a number; reported just below
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        errors[field] = "Enter a number."
        return None
    if whole and value != int(value):
        errors[field] = "Enter a whole number."
    elif value < low or value > high:
        errors[field] = f"Must be between {low:,} and {high:,}."
    return int(value) if whole else round(value, 2)  # money is kept to the cent


def _not_a_dict(data):
    # The body was missing, not JSON, or JSON but not an object (e.g. a list).
    return None, {"form": "Invalid request."}


# ---------------------------------------------------- one function per form


def registration(data):
    """Create account: name, email, password."""
    if not isinstance(data, dict):
        return _not_a_dict(data)
    errors = {}
    name = _text(data, "name", errors, 60)
    email = _text(data, "email", errors, 254)
    if email and "email" not in errors:
        email = email.lower()  # one account per address, whatever the casing
        if not EMAIL_RE.match(email):
            errors["email"] = "Enter a valid email address."
    # The password is checked but never trimmed or changed: spaces count.
    password = data.get("password")
    if not isinstance(password, str) or len(password) < 8:
        errors["password"] = "Use at least 8 characters."
    elif len(password) > 128:
        errors["password"] = "Keep it under 128 characters."
    elif not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
        errors["password"] = "Include at least one letter and one number."
    return {"name": name, "email": email, "password": password}, errors


def login(data):
    """Log in: only checks both fields are present. Whether they're RIGHT is
    decided in app.py against the stored hash."""
    if not isinstance(data, dict):
        return _not_a_dict(data)
    errors = {}
    email = data.get("email")
    password = data.get("password")
    # Lowercased the same way as at sign-up, so "Sam@X.com" finds "sam@x.com".
    email = email.strip().lower() if isinstance(email, str) else ""
    if not email or len(email) > 254:
        errors["email"] = "Enter your email."
    if not isinstance(password, str) or not password or len(password) > 128:
        errors["password"] = "Enter your password."
    return {"email": email, "password": password}, errors


def profile(data):
    """Profile: age (whole number) and monthly spending (sets the freedom number)."""
    if not isinstance(data, dict):
        return _not_a_dict(data)
    errors = {}
    age = _number(data, "age", errors, 16, 100, whole=True)
    spending = _number(data, "monthly_spending", errors, 0, 1_000_000)
    return {"age": age, "monthly_spending": spending}, errors


def account(data):
    """One account: name, type, balance, monthly deposit, yearly return (%)."""
    if not isinstance(data, dict):
        return _not_a_dict(data)
    errors = {}
    name = _text(data, "name", errors, 60)
    kind = data.get("type")  # "kind" because `type` is a built-in Python name
    # Check it's a string first: `[] in ACCOUNT_TYPES` raises TypeError
    # (a list can't be looked up in a set), which would crash the request.
    if not isinstance(kind, str) or kind not in ACCOUNT_TYPES:
        errors["type"] = "Pick an account type."
    balance = _number(data, "balance", errors, 0, 100_000_000)  # debt is entered as a positive amount owed
    monthly = _number(data, "monthly_contribution", errors, 0, 1_000_000)
    annual_return = _number(data, "annual_return", errors, -20, 30)  # percent, e.g. 7 for 7%
    # Only these five fields are returned, so anything else in the request
    # (id, user_id, created_at...) is ignored.
    return {
        "name": name,
        "type": kind,
        "balance": balance,
        "monthly_contribution": monthly,
        "annual_return": annual_return,
    }, errors


def income(data):
    """One source of income: a name and its monthly amount after tax."""
    if not isinstance(data, dict):
        return _not_a_dict(data)
    errors = {}
    name = _text(data, "name", errors, 60)
    monthly = _number(data, "monthly_amount", errors, 0, 1_000_000)
    return {"name": name, "monthly_amount": monthly}, errors
