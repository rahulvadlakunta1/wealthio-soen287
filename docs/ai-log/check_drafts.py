"""Proves the problems found in the AI drafts (draft-answer.md), then runs the
same cases against the real app.

Run from the project folder:
    SECRET_KEY=anything python docs/ai-log/check_drafts.py
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time

from werkzeug.security import check_password_hash, generate_password_hash

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

print("--- the AI drafts ---")

# Draft 1: only checks a hash when the email exists, so the reply time
# tells an attacker which emails have accounts.
stored = generate_password_hash("abcd1234")
start = time.perf_counter()
check_password_hash(stored, "wrong1234")  # known email: a slow scrypt check
known = (time.perf_counter() - start) * 1000
print(f"draft login: known email ~{known:.0f} ms, unknown email ~0 ms (no hash check at all)")

# Draft 2: float("nan") is accepted and saved as NaN, which is not valid JSON.
print("draft update: float('nan') is saved as", json.dumps({"balance": float("nan")}))

# Draft 5: load, change, save with no lock around it -> two requests at once lose one.
work = tempfile.mkdtemp()
path = os.path.join(work, "accounts.json")
with open(path, "w") as f:
    json.dump([], f)


def draft_create(n):
    with open(path) as f:
        records = json.load(f)
    time.sleep(0.05)  # widen the gap between read and write so the race shows every time
    records.append({"id": n})
    with open(path, "w") as f:
        json.dump(records, f)


threads = [threading.Thread(target=draft_create, args=(i,)) for i in range(2)]
for t in threads:
    t.start()
for t in threads:
    t.join()
with open(path) as f:
    print("draft save_records: 2 creates at once ->", len(json.load(f)), "record saved")
shutil.rmtree(work)

print("--- the shipped app ---")
os.environ.setdefault("SECRET_KEY", "check-only")
data = tempfile.mkdtemp()
os.environ["DATA_DIR"] = data
import app as wealthio  # noqa: E402

wealthio.app.config["DATA_DIR"] = data
client = wealthio.app.test_client()
client.post("/api/register", json={"name": "A", "email": "a@x.com", "password": "abcd1234"})


def login_ms(email):
    wealthio.failed_logins.clear()
    start = time.perf_counter()
    wealthio.app.test_client().post("/api/login", json={"email": email, "password": "wrong1234"})
    return (time.perf_counter() - start) * 1000


print(f"login: known email {login_ms('a@x.com'):.0f} ms, unknown email {login_ms('nobody@x.com'):.0f} ms")
r = client.post("/api/accounts", json={"name": "n", "type": "cash", "balance": "nan",
                                        "monthly_contribution": 0, "annual_return": 0})
print("balance 'nan' ->", r.status_code, r.get_json())


def create(i):
    c = wealthio.app.test_client()
    c.post("/api/login", json={"email": "a@x.com", "password": "abcd1234"})
    c.post("/api/accounts", json={"name": f"a{i}", "type": "cash", "balance": 1,
                                  "monthly_contribution": 0, "annual_return": 0})


wealthio.failed_logins.clear()
threads = [threading.Thread(target=create, args=(i,)) for i in range(20)]
for t in threads:
    t.start()
for t in threads:
    t.join()
print("20 creates at once ->", len(client.get("/api/accounts").get_json()["items"]), "saved")
shutil.rmtree(data)
