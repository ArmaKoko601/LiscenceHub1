import os
import sqlite3
from werkzeug.security import generate_password_hash

db_path = os.environ.get("LICENSEHUB_DB", "licensehub.db")
username = os.environ.get("ADMIN_USERNAME")
password = os.environ.get("ADMIN_PASSWORD")
if not username or not password or len(password) < 12:
    raise SystemExit("Définis ADMIN_USERNAME et ADMIN_PASSWORD (12 caractères minimum).")

con = sqlite3.connect(db_path)
con.execute("""CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL
)""")
con.execute("INSERT INTO admins(username, password_hash) VALUES (?, ?)",
            (username, generate_password_hash(password)))
con.commit()
con.close()
print("Compte administrateur créé.")
