# Deploying Wealthio (PythonAnywhere, free tier)

Why PythonAnywhere: it runs Flask directly and **keeps the files the app writes**, so
`data/users.json`, `data/accounts.json` and `data/incomes.json` survive between requests and restarts.
Vercel and Render's free tier don't keep written files, so every account would disappear.

## 1. Get the code onto PythonAnywhere

1. Create a free account at pythonanywhere.com (your username becomes the URL:
   `https://<username>.pythonanywhere.com`).
2. Open a **Bash console** (Consoles → Bash) and run:

```bash
git clone <your GitHub repository URL> wealthio-mvp
cd wealthio-mvp
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
python3 -c "import secrets; print(secrets.token_hex(32))"   # copy this: it's your SECRET_KEY
```

## 2. Create the web app

Web tab → **Add a new web app** → **Manual configuration** (not "Flask") → the newest Python version offered.

Then on the Web tab:

- **Virtualenv:** `/home/<username>/wealthio-mvp/.venv`
- **Source code:** `/home/<username>/wealthio-mvp`
- **Static files:** URL `/static/` → Directory `/home/<username>/wealthio-mvp/static`
- **Force HTTPS:** on

## 3. Edit the WSGI file

Click the WSGI configuration file link on the Web tab, delete everything in it, and paste:

```python
import os
import sys

# Secrets and settings live here, on the server, never in the Git repository.
os.environ["SECRET_KEY"] = "PASTE-THE-LONG-RANDOM-STRING-FROM-STEP-1"
os.environ["COOKIE_SECURE"] = "1"   # the site is HTTPS, so the session cookie is HTTPS-only
os.environ["TRUST_PROXY"] = "1"     # read the visitor's real IP from PythonAnywhere's proxy

project = "/home/<username>/wealthio-mvp"
if project not in sys.path:
    sys.path.insert(0, project)

from app import app as application  # noqa: E402
```

Replace `<username>` and the secret, save, then press **Reload** on the Web tab.

## 4. Check it

- Open `https://<username>.pythonanywhere.com`: the landing page calculator should work without logging in.
- Create an account, add an account and an income source, reload: they should still be there.
- Open `https://<username>.pythonanywhere.com/api/accounts` in a private window: it should say
  `{"error": "Please log in."}`.
- If something fails, the **error log** link on the Web tab shows the Python traceback (users never see it).

## Updating after a change

```bash
cd ~/wealthio-mvp && git pull
```

then press **Reload** on the Web tab.

## Notes

- Debug mode is off: PythonAnywhere runs `app` through its own server, and `app.run(debug=...)` only
  applies to `python app.py` on your own machine.
- The free tier asks you to log in and confirm the app every 3 months or it is disabled.
- The `data/` folder is created on first sign-up and is git-ignored, so `git pull` never overwrites user data.
