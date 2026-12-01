"""End-to-end tests through Flask's test client (no browser, no real server).

Run from the project folder:
    python -m unittest discover tests
"""
import os
import shutil
import sys
import tempfile
import unittest

# Settings must exist before app.py is imported (it reads them at import time).
os.environ.setdefault("SECRET_KEY", "test-secret-not-for-real-use")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as wealthio  # noqa: E402

GOOD_ACCOUNT = {
    "name": "TFSA",
    "type": "investment",
    "balance": 5000,
    "monthly_contribution": 300,
    "annual_return": 7,
}


class WealthioTestCase(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp()
        wealthio.app.config["DATA_DIR"] = self.data
        wealthio.failed_logins.clear()
        wealthio.new_accounts.clear()
        self.client = wealthio.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.data)

    # helpers -------------------------------------------------------------
    def new_client(self):
        return wealthio.app.test_client()

    def register(self, client, email="sam@example.com", password="abcd1234", name="Sam"):
        return client.post("/api/register", json={"name": name, "email": email, "password": password})


class AuthTests(WealthioTestCase):
    def test_register_stores_a_hash_not_the_password(self):
        r = self.register(self.client)
        self.assertEqual(r.status_code, 201)
        with open(os.path.join(self.data, "users.json")) as f:
            saved = f.read()
        self.assertNotIn("abcd1234", saved)
        self.assertIn("scrypt:", saved)

    def test_register_logs_you_in(self):
        self.register(self.client)
        self.assertEqual(self.client.get("/api/me").status_code, 200)

    def test_duplicate_email_is_rejected_whatever_the_case(self):
        self.register(self.client)
        r = self.register(self.new_client(), email="SAM@Example.com")
        self.assertEqual(r.status_code, 409)

    def test_login_wrong_password_gives_generic_message(self):
        self.register(self.client)
        other = self.new_client()
        wrong = other.post("/api/login", json={"email": "sam@example.com", "password": "nope12345"})
        unknown = other.post("/api/login", json={"email": "nobody@example.com", "password": "nope12345"})
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.get_json(), unknown.get_json())  # doesn't reveal which emails exist

    def test_login_then_logout(self):
        self.register(self.client)
        c = self.new_client()
        r = c.post("/api/login", json={"email": "sam@example.com", "password": "abcd1234"})
        self.assertEqual(r.status_code, 200)
        c.post("/api/logout", json={})
        self.assertEqual(c.get("/api/me").status_code, 401)

    def test_logout_kills_a_copied_session_cookie(self):
        # Someone copies the session cookie (shared computer, stolen laptop).
        # After the real user logs out, that copy must stop working too.
        self.register(self.client)
        stolen = self.client.get_cookie("session").value
        self.client.post("/api/logout", json={})
        thief = self.new_client()
        thief.set_cookie("session", stolen)
        self.assertEqual(thief.get("/api/me").status_code, 401)

    def test_password_guessing_is_rate_limited(self):
        self.register(self.client)
        c = self.new_client()
        for _ in range(wealthio.LOGIN_MAX_FAILURES):
            c.post("/api/login", json={"email": "sam@example.com", "password": "wrong1234"})
        r = c.post("/api/login", json={"email": "sam@example.com", "password": "abcd1234"})
        self.assertEqual(r.status_code, 429)

    def test_mass_registration_is_rate_limited(self):
        for i in range(wealthio.REGISTER_MAX_PER_IP):
            self.assertEqual(self.register(self.new_client(), email=f"user{i}@example.com").status_code, 201)
        r = self.register(self.new_client(), email="one-too-many@example.com")
        self.assertEqual(r.status_code, 429)

    def test_old_failures_expire_and_are_forgotten(self):
        wealthio.failed_logins["203.0.113.9"] = [0.0] * wealthio.LOGIN_MAX_FAILURES  # long ago
        self.assertFalse(wealthio.too_many_failures("203.0.113.9"))
        self.assertNotIn("203.0.113.9", wealthio.failed_logins)

    def test_dashboard_page_redirects_when_logged_out(self):
        r = self.client.get("/dashboard")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/login"))

    def test_api_requires_login(self):
        self.assertEqual(self.client.get("/api/accounts").status_code, 401)
        self.assertEqual(self.client.post("/api/accounts", json=GOOD_ACCOUNT).status_code, 401)


class AccountTests(WealthioTestCase):
    def setUp(self):
        super().setUp()
        self.register(self.client)

    def test_create_read_update_delete(self):
        created = self.client.post("/api/accounts", json=GOOD_ACCOUNT)
        self.assertEqual(created.status_code, 201)
        account_id = created.get_json()["item"]["id"]

        listed = self.client.get("/api/accounts").get_json()["items"]
        self.assertEqual([a["id"] for a in listed], [account_id])
        self.assertNotIn("user_id", listed[0])

        updated = self.client.put(f"/api/accounts/{account_id}", json={**GOOD_ACCOUNT, "balance": 6000})
        self.assertEqual(updated.get_json()["item"]["balance"], 6000)

        self.assertEqual(self.client.delete(f"/api/accounts/{account_id}", json={}).status_code, 200)
        self.assertEqual(self.client.get("/api/accounts").get_json()["items"], [])

    def test_invalid_account_returns_field_errors(self):
        r = self.client.post("/api/accounts", json={**GOOD_ACCOUNT, "balance": "lots", "type": "crypto"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.get_json()["errors"]), {"balance", "type"})

    def test_garbage_bodies_never_crash_the_server(self):
        bodies = [[], "text", 42, None, {"type": []}, {"balance": True}, {"name": "x" * 10_000}]
        for body in bodies:
            r = self.client.post("/api/accounts", json=body)
            # 400 = rejected by validation; 415 = no JSON body at all (json=None).
            self.assertIn(r.status_code, (400, 415), body)

    def test_request_cannot_choose_its_own_owner(self):
        r = self.client.post("/api/accounts", json={**GOOD_ACCOUNT, "user_id": "someone-else"})
        self.assertEqual(r.status_code, 201)
        with open(os.path.join(self.data, "accounts.json")) as f:
            self.assertNotIn("someone-else", f.read())

    def test_profile_saves_and_validates(self):
        ok = self.client.put("/api/profile", json={"age": 25, "monthly_spending": 3000})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.client.get("/api/me").get_json()["user"]["profile"]["age"], 25)
        bad = self.client.put("/api/profile", json={"age": 7, "monthly_spending": -1})
        self.assertEqual(bad.status_code, 400)


class IncomeTests(WealthioTestCase):
    def setUp(self):
        super().setUp()
        self.register(self.client)

    def test_income_create_read_update_delete(self):
        created = self.client.post("/api/incomes", json={"name": "Salary", "monthly_amount": 4200})
        self.assertEqual(created.status_code, 201)
        income_id = created.get_json()["item"]["id"]
        self.client.post("/api/incomes", json={"name": "Tutoring", "monthly_amount": "350.50"})

        listed = self.client.get("/api/incomes").get_json()["items"]
        self.assertEqual(sorted(i["monthly_amount"] for i in listed), [350.5, 4200])

        updated = self.client.put(f"/api/incomes/{income_id}", json={"name": "Salary", "monthly_amount": 4500})
        self.assertEqual(updated.get_json()["item"]["monthly_amount"], 4500)

        self.assertEqual(self.client.delete(f"/api/incomes/{income_id}", json={}).status_code, 200)
        self.assertEqual(len(self.client.get("/api/incomes").get_json()["items"]), 1)

    def test_invalid_income_is_rejected(self):
        r = self.client.post("/api/incomes", json={"name": "", "monthly_amount": -5})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.get_json()["errors"]), {"name", "monthly_amount"})

    def test_unknown_collection_is_404(self):
        self.assertEqual(self.client.get("/api/users").status_code, 404)
        self.assertEqual(self.client.post("/api/users", json={}).status_code, 404)


class IsolationTests(WealthioTestCase):
    """The core security promise: users only ever see their own data."""

    def test_user_b_cannot_read_change_or_delete_user_a_accounts(self):
        alice, bob = self.new_client(), self.new_client()
        self.register(alice, email="alice@example.com")
        self.register(bob, email="bob@example.com")
        account_id = alice.post("/api/accounts", json=GOOD_ACCOUNT).get_json()["item"]["id"]

        self.assertEqual(bob.get("/api/accounts").get_json()["items"], [])
        self.assertEqual(bob.put(f"/api/accounts/{account_id}", json=GOOD_ACCOUNT).status_code, 404)
        self.assertEqual(bob.delete(f"/api/accounts/{account_id}", json={}).status_code, 404)

        # Alice's account is untouched.
        mine = alice.get("/api/accounts").get_json()["items"]
        self.assertEqual(mine[0]["balance"], GOOD_ACCOUNT["balance"])

    def test_user_b_cannot_touch_user_a_income(self):
        alice, bob = self.new_client(), self.new_client()
        self.register(alice, email="alice@example.com")
        self.register(bob, email="bob@example.com")
        income_id = alice.post("/api/incomes", json={"name": "Salary", "monthly_amount": 4200}).get_json()["item"]["id"]

        self.assertEqual(bob.get("/api/incomes").get_json()["items"], [])
        self.assertEqual(bob.put(f"/api/incomes/{income_id}", json={"name": "Mine now", "monthly_amount": 1}).status_code, 404)
        self.assertEqual(bob.delete(f"/api/incomes/{income_id}", json={}).status_code, 404)
        self.assertEqual(alice.get("/api/incomes").get_json()["items"][0]["name"], "Salary")

    def test_a_forged_session_cookie_is_ignored(self):
        self.client.set_cookie("session", "eyJ1c2VyX2lkIjoiYWJjIn0.forged.signature")
        self.assertEqual(self.client.get("/api/accounts").status_code, 401)


class HardeningTests(WealthioTestCase):
    def test_writes_must_be_json(self):
        self.register(self.client)
        r = self.client.post("/api/accounts", data=GOOD_ACCOUNT)  # a plain form post
        self.assertEqual(r.status_code, 415)

    def test_cross_site_origin_is_blocked(self):
        r = self.client.post(
            "/api/register",
            json={"name": "Eve", "email": "eve@example.com", "password": "abcd1234"},
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(r.status_code, 403)

    def test_security_headers_are_sent(self):
        r = self.client.get("/")
        self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")

    def test_unknown_api_route_is_json_404(self):
        r = self.client.get("/api/nope")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Not found."})

    def test_oversized_body_is_rejected(self):
        r = self.client.post("/api/register", data="x" * 20_000, content_type="application/json")
        self.assertEqual(r.status_code, 413)


if __name__ == "__main__":
    unittest.main()
