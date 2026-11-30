import os
import sqlite3
import secrets
import string
import hashlib
import hmac
import smtplib
from email.message import EmailMessage
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, abort
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.environ.get("LICENSEHUB_DB", os.path.join(BASE_DIR, "licensehub.db"))

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("Définis FLASK_SECRET_KEY avant de lancer le site (voir README.md).")

DURATIONS = {
    "Lifetime": None,
    "30 jours": 30,
    "14 jours": 14,
    "7 jours": 7,
    "1 jour": 1,
}

def now_utc():
    return datetime.now(timezone.utc)

def iso(dt):
    return dt.astimezone(timezone.utc).isoformat() if dt else None

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS licenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                license_key TEXT UNIQUE NOT NULL,
                plan TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT,
                status TEXT NOT NULL DEFAULT 'unused',
                customer_email TEXT,
                device_id TEXT,
                activated_at TEXT
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS api_tokens (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                token_hash TEXT NOT NULL
            )
        """)

def require_admin(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def csrf_ok():
    token = session.get("csrf_token", "")
    supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    return bool(token and supplied and hmac.compare_digest(token, supplied))

@app.before_request
def protect_forms():
    if request.method == "POST" and request.endpoint not in ("api_activate", "api_validate"):
        if session.get("admin_id") and not csrf_ok():
            abort(400, "Jeton de sécurité invalide. Recharge la page et réessaie.")

def make_key():
    alphabet = string.ascii_uppercase + string.digits
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))

def send_license_email(to_email, key, plan):
    host = os.environ.get("SMTP_HOST")
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")
    sender = os.environ.get("SMTP_FROM", user or "")
    if not all([host, user, password, sender]):
        return False
    msg = EmailMessage()
    msg["Subject"] = f"Votre licence LicenseHub ({plan})"
    msg["From"] = sender
    msg["To"] = to_email
    msg.set_content(
        f"Merci pour votre achat !\\n\\nVotre clé LicenseHub : {key}\\n"
        f"Formule : {plan}\\n\\nOuvrez votre logiciel et saisissez cette clé pour l'activer."
    )
    port = int(os.environ.get("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        smtp.starttls()
        smtp.login(user, password)
        smtp.send_message(msg)
    return True

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with db() as con:
            admin = con.execute("SELECT * FROM admins WHERE username = ?", (username,)).fetchone()
        if admin and check_password_hash(admin["password_hash"], password):
            session.clear()
            session["admin_id"] = admin["id"]
            session["username"] = admin["username"]
            session["csrf_token"] = secrets.token_urlsafe(32)
            return redirect(url_for("dashboard"))
        flash("Identifiants incorrects.", "error")
    return render_template("login.html")

@app.post("/logout")
@require_admin
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/")
def home():
    if session.get("admin_id"):
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))

@app.get("/dashboard")
@require_admin
def dashboard():
    with db() as con:
        stats = {
            "total": con.execute("SELECT COUNT(*) FROM licenses").fetchone()[0],
            "unused": con.execute("SELECT COUNT(*) FROM licenses WHERE status='unused'").fetchone()[0],
            "active": con.execute("SELECT COUNT(*) FROM licenses WHERE status='active'").fetchone()[0],
            "revoked": con.execute("SELECT COUNT(*) FROM licenses WHERE status='revoked'").fetchone()[0],
        }
        licenses = con.execute("SELECT * FROM licenses ORDER BY id DESC LIMIT 100").fetchall()
    return render_template("dashboard.html", stats=stats, licenses=licenses, plans=list(DURATIONS))

@app.post("/licenses/create")
@require_admin
def create_licenses():
    plan = request.form.get("plan", "")
    try:
        quantity = int(request.form.get("quantity", "1"))
    except ValueError:
        quantity = 0
    email = request.form.get("email", "").strip() or None
    if plan not in DURATIONS or not 1 <= quantity <= 100:
        flash("Choisis une durée valide et un nombre de clés entre 1 et 100.", "error")
        return redirect(url_for("dashboard"))

    created = []
    with db() as con:
        for _ in range(quantity):
            key = make_key()
            while con.execute("SELECT 1 FROM licenses WHERE license_key=?", (key,)).fetchone():
                key = make_key()
            created_at = now_utc()
            days = DURATIONS[plan]
            expires_at = iso(created_at + timedelta(days=days)) if days else None
            con.execute(
                "INSERT INTO licenses (license_key, plan, created_at, expires_at, status, customer_email) VALUES (?, ?, ?, ?, 'unused', ?)",
                (key, plan, iso(created_at), expires_at, email)
            )
            created.append(key)

    if email and quantity == 1:
        try:
            sent = send_license_email(email, created[0], plan)
            flash("Licence créée et email envoyé." if sent else "Licence créée. Configure SMTP pour envoyer automatiquement les emails.", "success")
        except Exception:
            app.logger.exception("Échec envoi email")
            flash("Licence créée, mais l'envoi email a échoué. Vérifie la configuration SMTP.", "error")
    else:
        flash(f"{quantity} clé(s) {plan} créée(s).", "success")
    return redirect(url_for("dashboard"))

@app.post("/licenses/<int:license_id>/revoke")
@require_admin
def revoke_license(license_id):
    with db() as con:
        cur = con.execute("UPDATE licenses SET status='revoked' WHERE id=? AND status!='revoked'", (license_id,))
        if cur.rowcount:
            flash("Licence révoquée.", "success")
        else:
            flash("Licence introuvable ou déjà révoquée.", "error")
    return redirect(url_for("dashboard"))

@app.post("/licenses/<int:license_id>/reset")
@require_admin
def reset_license(license_id):
    with db() as con:
        cur = con.execute(
            "UPDATE licenses SET status='unused', device_id=NULL, activated_at=NULL WHERE id=? AND status='active'",
            (license_id,)
        )
    flash("Activation réinitialisée." if cur.rowcount else "Impossible de réinitialiser cette licence.", "success" if cur.rowcount else "error")
    return redirect(url_for("dashboard"))

@app.post("/api/activate")
def api_activate():
    data = request.get_json(silent=True) or {}
    key = str(data.get("key", "")).strip().upper()
    device_id = str(data.get("device_id", "")).strip()
    if not key or not device_id or len(device_id) > 200:
        return jsonify(ok=False, message="Clé ou identifiant appareil manquant."), 400

    with db() as con:
        lic = con.execute("SELECT * FROM licenses WHERE license_key=?", (key,)).fetchone()
        if not lic:
            return jsonify(ok=False, message="Clé inconnue."), 404
        if lic["status"] == "revoked":
            return jsonify(ok=False, message="Cette licence a été désactivée."), 403
        if lic["expires_at"] and datetime.fromisoformat(lic["expires_at"]) <= now_utc():
            return jsonify(ok=False, message="Cette licence a expiré."), 403
        if lic["device_id"] and lic["device_id"] != device_id:
            return jsonify(ok=False, message="Cette clé est déjà associée à un autre appareil."), 403
        if lic["status"] == "unused":
            con.execute(
                "UPDATE licenses SET status='active', device_id=?, activated_at=? WHERE id=?",
                (device_id, iso(now_utc()), lic["id"])
            )
    return jsonify(ok=True, plan=lic["plan"], expires_at=lic["expires_at"], message="Licence valide.")

@app.post("/api/validate")
def api_validate():
    data = request.get_json(silent=True) or {}
    key = str(data.get("key", "")).strip().upper()
    device_id = str(data.get("device_id", "")).strip()
    with db() as con:
        lic = con.execute("SELECT * FROM licenses WHERE license_key=?", (key,)).fetchone()
    if not lic:
        return jsonify(ok=False, message="Clé inconnue."), 404
    if lic["status"] == "revoked":
        return jsonify(ok=False, message="Licence désactivée."), 403
    if lic["expires_at"] and datetime.fromisoformat(lic["expires_at"]) <= now_utc():
        return jsonify(ok=False, message="Licence expirée."), 403
    if lic["status"] != "active" or not device_id or lic["device_id"] != device_id:
        return jsonify(ok=False, message="Licence non activée sur cet appareil."), 403
    return jsonify(ok=True, plan=lic["plan"], expires_at=lic["expires_at"])

if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=False)
