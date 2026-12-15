"""Dev-start for the homestream server (Windows).

Sets HS_MUSIC_DIR/HS_DATA_DIR, bootstraps an admin user whose password is
generated once at runtime and stored in data/admin_credentials.txt (never
printed to stdout), then runs uvicorn on 0.0.0.0:8000.
"""
import os
import pathlib
import secrets
import sys

BASE = pathlib.Path(__file__).resolve().parent
DATA = BASE / "data"
MUSIC = BASE / "music"
DATA.mkdir(exist_ok=True)

os.environ["HS_MUSIC_DIR"] = str(MUSIC)
os.environ["HS_DATA_DIR"] = str(DATA)

cred_file = DATA / "admin_credentials.txt"
if cred_file.exists():
    user, pw = cred_file.read_text(encoding="utf-8").splitlines()[:2]
else:
    user = "admin"
    pw = "hs-" + secrets.token_urlsafe(9)
    cred_file.write_text(f"{user}\n{pw}\n", encoding="utf-8")
    print(f"[start_server] created admin credentials in {cred_file}", flush=True)

os.environ["HS_ADMIN_USER"] = user
os.environ["HS_ADMIN_PASSWORD"] = pw

os.chdir(BASE)
sys.path.insert(0, str(BASE))

import uvicorn  # noqa: E402

uvicorn.run("app.main:app", host="0.0.0.0", port=8000, log_level="info")