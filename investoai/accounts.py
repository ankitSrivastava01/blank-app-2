"""Private accounts shared by the Streamlit and WSGI launchers."""
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from http.cookies import SimpleCookie

TTL = 8 * 3600
EVENTS = ("Top Stocks", "News Leaders", "Growth Stocks", "All Stocks", "Watchlist",
          "Added bookmark", "Removed bookmark", "Refresh", "Price Recovery")
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, email TEXT UNIQUE, name TEXT, salt BLOB, digest BLOB, created INTEGER);
CREATE TABLE IF NOT EXISTS verified (uid TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS codes (
 email TEXT, purpose TEXT, hash TEXT, expires INTEGER, PRIMARY KEY(email,purpose));
CREATE TABLE IF NOT EXISTS sessions (hash TEXT PRIMARY KEY, uid TEXT, expires INTEGER);
CREATE TABLE IF NOT EXISTS activity (uid TEXT, event TEXT, stamp INTEGER);
CREATE INDEX IF NOT EXISTS activity_uid ON activity(uid, stamp);
CREATE TABLE IF NOT EXISTS visits (day INTEGER PRIMARY KEY, total INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS attempts (label TEXT, stamp INTEGER);
"""


def digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def record(db, uid, event, now):
    db.execute("INSERT INTO activity VALUES (?,?,?)", (uid, event, now))
    db.execute("""DELETE FROM activity WHERE uid=? AND rowid NOT IN
                (SELECT rowid FROM activity WHERE uid=? ORDER BY rowid DESC LIMIT 100)""", (uid, uid))


def history(db, uid=None):
    sql = """SELECT name,email,event,stamp FROM activity JOIN users ON users.id=activity.uid """
    if uid:
        sql += "WHERE uid=? "
    rows = db.execute(sql + "ORDER BY activity.rowid DESC LIMIT 100", (uid,) if uid else ())
    return [dict(row) for row in rows]


def send_code(email, purpose, code):
    sender = os.getenv("INVESTO_FROM_EMAIL")
    key = os.getenv("RESEND_API_KEY")
    if not sender or not key:
        raise ValueError("Email delivery is not configured. Please contact the site owner.")
    label = "verify your email" if purpose == "signup" else "reset your password"
    payload = json.dumps({"from": sender, "to": [email], "subject": "InvestoAI account code",
                          "text": f"Use {code} to {label} on InvestoAI within 10 minutes. "
                                  "Never share this code. Ignore this message if you did not request it."})
    try:
        with closing(http.client.HTTPSConnection("api.resend.com", timeout=7)) as conn:
            conn.request("POST", "/emails", payload, {"Authorization": "Bearer " + key,
                         "Content-Type": "application/json", "User-Agent": "InvestoAI/1"})
            if conn.getresponse().status != 200:
                raise OSError
    except (OSError, http.client.HTTPException, ValueError):
        raise ValueError("Could not send the code. Please try again later.") from None


def issue(db, email, purpose, client, now):
    if purpose not in ("signup", "reset"):
        raise ValueError("Invalid request.")
    db.execute("DELETE FROM codes WHERE expires<=?", (now,))
    db.execute("DELETE FROM attempts WHERE stamp<=?", (now - 900,))
    for label, limit in [("recipient:" + email, 3), ("sender:" + client, 30), ("mail", 100)]:
        key = fingerprint(label)
        if db.execute("SELECT count(*) FROM attempts WHERE label=?", (key,)).fetchone()[0] >= limit:
            raise ValueError("Too many requests. Try again in 15 minutes.")
        db.execute("INSERT INTO attempts VALUES (?,?)", (key, now))
    db.commit()
    code = secrets.token_hex(8)
    send_code(email, purpose, code)
    db.execute("INSERT OR REPLACE INTO codes VALUES (?,?,?,?)",
               (email, purpose, fingerprint(code), now + 600))


def dispatch(folder, token, body, client):
    try:
        if not isinstance(body, dict) or any(not isinstance(v, str) for v in body.values()):
            raise ValueError("Invalid request.")
        if os.getenv("RENDER") == "true" and not os.path.ismount(folder.resolve().parent):
            return {"error": "Accounts need a persistent data disk. Stock screens remain available."}, token
        folder.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(folder / "accounts.sqlite3")) as db:
            db.row_factory = sqlite3.Row
            db.executescript(SCHEMA)
            with db:
                return handle(db, token, body, client)
    except UnicodeError:
        return {"error": "Invalid characters."}, token
    except ValueError as error:
        return {"error": str(error)}, token
    except (OSError, sqlite3.Error):
        return {"error": "Accounts temporarily unavailable."}, token


def handle(db, token, body, client):
    now = int(time.time())
    action = body.get("action")
    # IST has no daylight saving transitions. Store just a day and a count.
    today = (now + 19800) // 86400
    if action == "visit":
        db.execute("""INSERT INTO visits VALUES (?, 1)
                      ON CONFLICT(day) DO UPDATE SET total=total+1""", (today,))
        return {"ok": True}, token
    user = db.execute("""SELECT id,name,email,created FROM users JOIN sessions ON id=sessions.uid JOIN verified ON id=verified.uid
                       WHERE hash=? AND expires>?""", (fingerprint(token), now)).fetchone()
    event = None
    if action in ("signup", "login", "reset", "code"):
        email = body.get("email", "").strip().lower()
        password = body.get("password", "")
        if len(email) > 254 or not re.fullmatch(r"[a-z0-9._%+'-]+@[a-z0-9.-]+\.[a-z]{2,63}", email):
            raise ValueError("Enter a valid email.")
        if action == "code":
            issue(db, email, body.get("purpose"), client, now)
            return {"sent": True}, token
        if not 12 <= len(password) <= 128:
            raise ValueError("Use a password of 12 to 128 characters.")
        db.execute("DELETE FROM attempts WHERE stamp<=?", (now - 900,))
        for key, limit in [(fingerprint(client), 60), (fingerprint(email), 8)]:
            if db.execute("SELECT count(*) FROM attempts WHERE label=?", (key,)).fetchone()[0] >= limit:
                raise ValueError("Too many attempts. Try again in 15 minutes.")
            db.execute("INSERT INTO attempts VALUES (?,?)", (key, now))
        db.commit()
        # Serialize login and reset so an old password cannot create a session after revocation.
        db.execute("BEGIN IMMEDIATE")
        if action in ("signup", "reset"):
            code = fingerprint(body.get("code", "").strip().lower())
            removed = db.execute("DELETE FROM codes WHERE email=? AND purpose=? AND hash=? AND expires>?",
                                 (email, action, code, now))
            if not removed.rowcount:
                raise ValueError("Invalid or expired code. Check your email or request another code.")
        row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if action == "signup":
            name = body.get("name", "").strip()
            if not 1 <= len(name) <= 60:
                raise ValueError("Enter a display name up to 60 characters.")
            salt = secrets.token_bytes(16)
            hashed = digest(password, salt)
            if row:
                raise ValueError("Unable to create account. Try signing in.")
            db.execute("INSERT INTO users VALUES (?,?,?,?,?,?)",
                       (secrets.token_hex(16), email, name, salt, hashed, now))
            db.execute("INSERT INTO verified SELECT id FROM users WHERE email=?", (email,))
            db.execute("DELETE FROM codes WHERE email=?", (email,))
            event = "Account created"
        elif action == "reset":
            if not row:
                return {"error": "No account for this email. Create an account first."}, token
            salt = secrets.token_bytes(16)
            db.execute("UPDATE users SET salt=?, digest=? WHERE email=?", (salt, digest(password, salt), email))
            db.execute("INSERT OR IGNORE INTO verified VALUES (?)", (row["id"],))
            db.execute("DELETE FROM sessions WHERE uid=?", (row["id"],))
            db.execute("DELETE FROM codes WHERE email=?", (email,))
            db.execute("DELETE FROM attempts WHERE label=?", (fingerprint(email),))
            record(db, row["id"], "Password reset", now)
            return {"reset": True}, ""
        else:
            hashed = digest(password, row["salt"] if row else secrets.token_bytes(16))
            if not row or not hmac.compare_digest(row["digest"], hashed):
                raise ValueError("Incorrect email or password.")
            if not db.execute("SELECT 1 FROM verified WHERE uid=?", (row["id"],)).fetchone():
                raise ValueError("Use Forgot password to verify this existing account.")
            event = "Signed in"
        db.execute("DELETE FROM attempts WHERE label=?", (fingerprint(email),))
        user = db.execute("SELECT id,name,email,created FROM users WHERE email=?", (email,)).fetchone()
        db.execute("DELETE FROM sessions WHERE expires<=? OR hash=?", (now, fingerprint(token)))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES (?,?,?)", (fingerprint(token), user["id"], now + TTL))
    elif not user:
        return {"user": None}, ""
    elif action == "logout":
        db.execute("DELETE FROM sessions WHERE hash=?", (fingerprint(token),))
        event = "Signed out"
    elif action == "edit":
        name = body.get("name", "").strip()
        if not 1 <= len(name) <= 60:
            raise ValueError("Enter a display name up to 60 characters.")
        db.execute("UPDATE users SET name=? WHERE id=?", (name, user["id"]))
        user = dict(user, name=name)
        event = "Profile updated"
    elif action == "track":
        event = body.get("event")
        if event not in EVENTS:
            raise ValueError("Invalid activity.")
    elif action not in ("profile", "admin"):
        raise ValueError("Unknown action.")
    uid = user["id"]
    admin = uid in os.getenv("INVESTO_ADMIN_IDS", "").split(",")
    if event:
        record(db, uid, event, now)
    if action == "logout":
        return {"user": None}, ""
    if action == "track":
        return {"ok": True}, token
    if action == "admin":
        if not admin:
            raise ValueError("Admin access required.")
        visits = {label: db.execute("SELECT coalesce(sum(total),0) FROM visits WHERE day BETWEEN ? AND ?",
                                    (today - days + 1, today)).fetchone()[0]
                  for label, days in (("today", 1), ("week", 7), ("month", 30))}
        visits["total"] = db.execute("SELECT coalesce(sum(total),0) FROM visits").fetchone()[0]
        return {"visits": visits, "total": db.execute("SELECT count(*) FROM users").fetchone()[0],
                "activity": history(db)}, token
    return {"user": dict(user, admin=admin), "activity": history(db, uid)}, token


def api(folder, env, start):
    headers = [("Content-Type", "application/json"), ("Cache-Control", "private, no-store")]
    if env["REQUEST_METHOD"] != "POST" or env.get("HTTP_X_INVESTO") != "1":
        start("403 Forbidden", headers)
        return [b'{}']
    try:
        size = int(env.get("CONTENT_LENGTH") or 0)
        if not 0 < size <= 4096:
            raise ValueError
        body = json.loads(env["wsgi.input"].read(size))
    except (ValueError, RecursionError):
        start("400 Bad Request", headers)
        return [b'{}']
    secure = os.getenv("RENDER") == "true" or env.get("wsgi.url_scheme") == "https"
    name = "__Host-investo" if secure else "investo"
    cookie = SimpleCookie(env.get("HTTP_COOKIE", "")).get(name)
    token = cookie.value if cookie else ""
    result, new = dispatch(folder, token, body, env.get("REMOTE_ADDR", "unknown"))
    if new != token:
        headers.append(("Set-Cookie", f"{name}={new}; Path=/; HttpOnly; SameSite=Strict; "
                        f"Max-Age={TTL if new else 0}" + ("; Secure" if secure else "")))
    start("200 OK", headers)
    return [json.dumps(result).encode()]
