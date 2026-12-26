#!/bin/sh
set -e

# The demo password in the README must never open the admin account on a public
# site: use ADMIN_PASSWORD, or a random one nobody knows when it isn't set.
python - <<'PY'
import os
import secrets
import sqlite3

from app.config import get_settings
from app.security.passwords import hash_password

password = os.getenv("ADMIN_PASSWORD")
if not password:
    print("ADMIN_PASSWORD is not set: admin sign-in is disabled.")
    password = secrets.token_urlsafe(32)
con = sqlite3.connect(get_settings().sqlite_path)
con.execute("UPDATE users SET password_hash = ? WHERE role = 'admin'", (hash_password(password),))
con.commit()
con.close()
PY

uvicorn app.api.main:app --host 127.0.0.1 --port 8000 &

# Open the public port only once sign-in can work.
python - <<'PY'
import time
import urllib.request

for _ in range(150):
    try:
        urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=5)
        break
    except OSError:
        time.sleep(2)
else:
    raise SystemExit("The API did not start.")
PY

exec streamlit run app/ui/streamlit_app.py \
    --server.port "${PORT:-7860}" --server.address 0.0.0.0 \
    --server.headless true --browser.gatherUsageStats false
