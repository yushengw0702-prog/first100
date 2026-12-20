"""Small account boundary for the optional public, single-instance deployment."""

from contextvars import ContextVar
import hashlib
import hmac
import os
import re
import secrets
import time

from fastapi import HTTPException


current_user = ContextVar("first100_user", default=None)
COOKIE = "first100_session"
LIFETIME = 60 * 60 * 24 * 14


def enabled():
    return os.environ.get("FIRST100_CLOUD") == "1"


def setup(db):
    db.execute("CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, email TEXT UNIQUE, salt TEXT, password TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS usage (day TEXT, user TEXT, calls INTEGER, PRIMARY KEY(day,user))")
    db.commit()


def consume(db):
    """Cap expensive task actions for each user and the shared API account."""
    user = current_user.get()
    if not user:
        raise HTTPException(401, "请先登录")
    day = time.strftime("%Y-%m-%d", time.gmtime())
    with db:
        personal = db.execute("SELECT calls FROM usage WHERE day=? AND user=?", (day, user)).fetchone()
        total = db.execute("SELECT COALESCE(SUM(calls),0) FROM usage WHERE day=?", (day,)).fetchone()[0]
        if (personal and personal[0] >= 10) or total >= 100:
            raise HTTPException(429, "今日 Agent 额度已用完，请明天再试")
        db.execute("INSERT INTO usage(day,user,calls) VALUES(?,?,1) ON CONFLICT(day,user) DO UPDATE SET calls=calls+1", (day, user))


def secret():
    value = os.environ.get("FIRST100_SESSION_SECRET", "")
    if len(value) < 32:
        raise RuntimeError("FIRST100_SESSION_SECRET must be at least 32 characters")
    return value.encode()


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 310000).hex()


def token(user):
    payload = f"{user}.{int(time.time()) + LIFETIME}"
    digest = hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{digest}"


def identity(request):
    raw = request.cookies.get(COOKIE, "")
    try:
        user, expiry, signature = raw.rsplit(".", 2)
        payload = f"{user}.{expiry}"
        expected = hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()
        if int(expiry) > time.time() and hmac.compare_digest(signature, expected):
            return user
    except (ValueError, TypeError):
        pass
    return None


def authenticate(db, email, password, register=False):
    email = str(email).strip().lower()
    if not re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,128}\.[^@\s]{2,64}", email):
        raise HTTPException(422, "请输入有效邮箱")
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise HTTPException(422, "密码需要 12 至 128 个字符")
    row = db.execute("SELECT id,salt,password FROM users WHERE email=?", (email,)).fetchone()
    if register:
        if row:
            raise HTTPException(409, "邮箱已注册")
        user = secrets.token_hex(16)
        salt = secrets.token_hex(16)
        with db:
            db.execute("INSERT INTO users VALUES(?,?,?,?)", (user, email, salt, password_hash(password, salt)))
        return user
    if not row or not hmac.compare_digest(row[2], password_hash(password, row[1])):
        raise HTTPException(401, "账号或密码错误")
    return row[0]


def public_path(path):
    if path in {"/", "/index.html", "/login.html", "/participant.html", "/relay.html", "/favicon.ico", "/api/public-status", "/api/relay"}:
        return True
    if path.startswith(("/landing/", "/join/", "/i/", "/api/auth/")):
        return True
    return path.endswith((".js", ".css", ".woff2", ".ttf", ".jpg", ".png", ".svg")) and not path.startswith("/files/")
