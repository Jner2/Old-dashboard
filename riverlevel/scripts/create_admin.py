import getpass
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from werkzeug.security import generate_password_hash

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from riverlevel.db import connect  # noqa: E402

DB_PATH = "/opt/riverlevel/data/river.db"
TZ = ZoneInfo("Asia/Manila")

def iso_now():
    return datetime.now(tz=TZ).isoformat(timespec="seconds")

def main():
    username = input("New admin username: ").strip()
    if not username:
        print("Username required.")
        return

    pw1 = getpass.getpass("New password: ")
    pw2 = getpass.getpass("Confirm password: ")
    if pw1 != pw2:
        print("Passwords do not match.")
        return

    ph = generate_password_hash(pw1)

    conn = connect(DB_PATH)
    try:
        conn.execute(
            "INSERT INTO users(username,password_hash,created_at) VALUES(?,?,?)",
            (username, ph, iso_now()),
        )
        conn.commit()
        print("Admin user created.")
    except Exception as e:
        print("Failed:", e)
    finally:
        conn.close()

if __name__ == "__main__":
    main()
