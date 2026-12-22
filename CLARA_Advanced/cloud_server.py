"""CLARA Cloud relay: account sessions, device pairing and private command queues.

This service never imports Windows automation modules and never executes user commands.
Each user's own desktop agent polls outbound over HTTPS and executes locally.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
DATA_DIR = Path(os.getenv("CLARA_DATA_DIR", str(ROOT / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.getenv("CLARA_DB_PATH", str(DATA_DIR / "clara_cloud.sqlite3")))
SESSION_HOURS = max(1, min(int(os.getenv("CLARA_SESSION_HOURS", "168")), 720))
COOKIE_SECURE = os.getenv("CLARA_COOKIE_SECURE", "true" if os.getenv("RENDER") else "false").lower() == "true"
ONLINE_SECONDS = 75
SESSION_COOKIE = "clara_session"
PBKDF2_ROUNDS = 310_000
DB_LOCK = threading.RLock()
RATE_LOCK = threading.Lock()
RATE_BUCKETS: dict[str, list[float]] = {}
PAIR_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

app = FastAPI(title="CLARA Cloud", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)


class Credentials(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=10, max_length=256)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value


class PairCodeRequest(BaseModel):
    device_name: str = Field(default="My Windows PC", min_length=1, max_length=80)


class PairRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)
    device_name: str = Field(default="Windows PC", min_length=1, max_length=80)


class CommandRequest(BaseModel):
    command: str = Field(min_length=1, max_length=1200)

    @field_validator("command")
    @classmethod
    def clean_command(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Command cannot be empty")
        return value


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_db() -> None:
    with DB_LOCK, _connect() as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pairing_codes (
            code_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at REAL NOT NULL,
            used_at REAL
        );
        CREATE TABLE IF NOT EXISTS devices (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            created_at REAL NOT NULL,
            last_seen REAL,
            revoked_at REAL
        );
        CREATE TABLE IF NOT EXISTS commands (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            device_id TEXT REFERENCES devices(id) ON DELETE SET NULL,
            command TEXT NOT NULL,
            status TEXT NOT NULL,
            reply TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_commands_queue ON commands(user_id, status, created_at);
        CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
        CREATE INDEX IF NOT EXISTS idx_devices_user ON devices(user_id, revoked_at);
        """)


initialize_db()


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt_hex, digest_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256" or int(rounds) != PBKDF2_ROUNDS:
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _rate_limit(request: Request, bucket: str, limit: int = 8, window: int = 600) -> None:
    ip = request.client.host if request.client else "unknown"
    key = f"{bucket}:{ip}"
    now = time.time()
    with RATE_LOCK:
        recent = [t for t in RATE_BUCKETS.get(key, []) if now - t < window]
        if len(recent) >= limit:
            raise HTTPException(429, "Too many attempts. Please try again later.")
        recent.append(now)
        RATE_BUCKETS[key] = recent


def _set_session(response: Response, user_id: str) -> None:
    raw = secrets.token_urlsafe(40)
    expires = time.time() + SESSION_HOURS * 3600
    with DB_LOCK, _connect() as db:
        db.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)", (_digest(raw), user_id, expires))
        db.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
    response.set_cookie(
        SESSION_COOKIE, raw, max_age=SESSION_HOURS * 3600, httponly=True,
        secure=COOKIE_SECURE, samesite="lax", path="/",
    )


def require_user(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE, "")
    if not token:
        raise HTTPException(401, "Please sign in to CLARA.")
    with DB_LOCK, _connect() as db:
        row = db.execute("""SELECT u.id,u.email FROM sessions s JOIN users u ON u.id=s.user_id
                           WHERE s.token_hash=? AND s.expires_at>?""", (_digest(token), time.time())).fetchone()
    if not row:
        raise HTTPException(401, "Your session has expired. Please sign in again.")
    return dict(row)


def require_agent(authorization: Annotated[str | None, Header()] = None) -> dict:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Missing device credential")
    with DB_LOCK, _connect() as db:
        row = db.execute("""SELECT id,user_id,name FROM devices
                           WHERE token_hash=? AND revoked_at IS NULL""", (_digest(token),)).fetchone()
        if row:
            db.execute("UPDATE devices SET last_seen=? WHERE id=?", (time.time(), row["id"]))
    if not row:
        raise HTTPException(401, "Device credential is invalid or revoked")
    return dict(row)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    # Cookie-authenticated mutations must originate from this same site.
    cookie_mutations = {"/api/auth/register", "/api/auth/login", "/api/auth/logout",
                        "/api/devices/pair-code", "/api/commands"}
    if request.method in {"POST", "DELETE"} and (request.url.path in cookie_mutations or request.url.path.startswith("/api/devices/")):
        origin = request.headers.get("origin")
        if origin:
            from urllib.parse import urlsplit
            expected_host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
            if urlsplit(origin).netloc.lower() != expected_host.lower():
                return JSONResponse({"detail": "Cross-site request rejected."}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
    )
    if COOKIE_SECURE:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.get("/api/status")
def status():
    return {"ok": True, "name": "CLARA", "mode": "cloud-relay", "secure_sessions": True}


@app.post("/api/auth/register")
def register(payload: Credentials, request: Request, response: Response):
    _rate_limit(request, "register", limit=5)
    user_id = str(uuid.uuid4())
    try:
        with DB_LOCK, _connect() as db:
            db.execute("INSERT INTO users(id,email,password_hash,created_at) VALUES(?,?,?,?)",
                       (user_id, payload.email, _hash_password(payload.password), time.time()))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "An account with this email already exists.")
    _set_session(response, user_id)
    return {"ok": True, "email": payload.email}


@app.post("/api/auth/login")
def login(payload: Credentials, request: Request, response: Response):
    _rate_limit(request, "login", limit=10)
    with DB_LOCK, _connect() as db:
        row = db.execute("SELECT id,email,password_hash FROM users WHERE email=?", (payload.email,)).fetchone()
    if not row or not _verify_password(payload.password, row["password_hash"]):
        raise HTTPException(401, "Email or password is incorrect.")
    _set_session(response, row["id"])
    return {"ok": True, "email": row["email"]}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE, "")
    if token:
        with DB_LOCK, _connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (_digest(token),))
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=COOKIE_SECURE, samesite="lax")
    return {"ok": True}


@app.get("/api/account")
def account(user: dict = Depends(require_user)):
    return {"ok": True, "email": user["email"]}


@app.post("/api/devices/pair-code")
def create_pair_code(payload: PairCodeRequest, request: Request, user: dict = Depends(require_user)):
    _rate_limit(request, f"pair-code:{user['id']}", limit=8, window=600)
    code = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(8))
    expires = time.time() + 600
    with DB_LOCK, _connect() as db:
        db.execute("INSERT INTO pairing_codes(code_hash,user_id,expires_at) VALUES(?,?,?)",
                   (_digest(code), user["id"], expires))
    return {"ok": True, "code": code, "expires_in": 600, "device_name": payload.device_name}


@app.post("/api/agent/pair")
def pair_agent(payload: PairRequest, request: Request):
    _rate_limit(request, "pair", limit=12)
    code = payload.code.strip().upper()
    token = secrets.token_urlsafe(48)
    device_id = str(uuid.uuid4())
    with DB_LOCK, _connect() as db:
        row = db.execute("SELECT user_id,expires_at,used_at FROM pairing_codes WHERE code_hash=?",
                         (_digest(code),)).fetchone()
        if not row or row["used_at"] is not None or row["expires_at"] < time.time():
            raise HTTPException(400, "Pairing code is invalid, expired or already used.")
        db.execute("UPDATE pairing_codes SET used_at=? WHERE code_hash=? AND used_at IS NULL",
                   (time.time(), _digest(code)))
        db.execute("INSERT INTO devices(id,user_id,name,token_hash,created_at,last_seen) VALUES(?,?,?,?,?,?)",
                   (device_id, row["user_id"], payload.device_name.strip(), _digest(token), time.time(), time.time()))
    return {"ok": True, "device_id": device_id, "device_token": token,
            "message": "Save this token privately. It is shown only once."}


@app.get("/api/devices")
def list_devices(user: dict = Depends(require_user)):
    with DB_LOCK, _connect() as db:
        rows = db.execute("SELECT id,name,created_at,last_seen,revoked_at FROM devices WHERE user_id=? ORDER BY created_at DESC",
                          (user["id"],)).fetchall()
    return {"devices": [dict(r, online=bool(not r["revoked_at"] and r["last_seen"] and time.time() - r["last_seen"] < ONLINE_SECONDS)) for r in rows]}


@app.delete("/api/devices/{device_id}")
def revoke_device(device_id: str, user: dict = Depends(require_user)):
    now = time.time()
    with DB_LOCK, _connect() as db:
        cur = db.execute("UPDATE devices SET revoked_at=? WHERE id=? AND user_id=? AND revoked_at IS NULL",
                         (now, device_id, user["id"]))
        if cur.rowcount:
            db.execute("UPDATE commands SET status='failed',reply='This desktop device was revoked.',updated_at=? "
                       "WHERE device_id=? AND status IN ('queued','running')", (now, device_id))
    if cur.rowcount == 0:
        raise HTTPException(404, "Device not found.")
    return {"ok": True}


@app.post("/api/commands", status_code=202)
def create_command(payload: CommandRequest, request: Request, user: dict = Depends(require_user)):
    _rate_limit(request, f"commands:{user['id']}", limit=30, window=60)
    command_id = str(uuid.uuid4())
    now = time.time()
    with DB_LOCK, _connect() as db:
        db.execute("DELETE FROM pairing_codes WHERE expires_at < ? OR used_at IS NOT NULL", (now - 86400,))
        db.execute("DELETE FROM commands WHERE status IN ('completed','failed') AND updated_at < ?", (now - 7 * 86400,))
        device = db.execute("SELECT id,last_seen FROM devices WHERE user_id=? AND revoked_at IS NULL ORDER BY last_seen DESC LIMIT 1",
                            (user["id"],)).fetchone()
        if not device or not device["last_seen"] or now - device["last_seen"] > ONLINE_SECONDS:
            raise HTTPException(409, "Your CLARA desktop agent is offline. Start it on your Windows PC and try again.")
        pending = db.execute("SELECT COUNT(*) FROM commands WHERE user_id=? AND status IN ('queued','running')",
                             (user["id"],)).fetchone()[0]
        if pending >= 25:
            raise HTTPException(429, "Too many pending commands. Wait for CLARA to finish the current work.")
        db.execute("INSERT INTO commands(id,user_id,device_id,command,status,created_at,updated_at) VALUES(?,?,?,?,'queued',?,?)",
                   (command_id, user["id"], device["id"], payload.command, now, now))
    return {"ok": True, "command_id": command_id, "status": "queued"}


@app.get("/api/commands/{command_id}")
def get_command(command_id: str, user: dict = Depends(require_user)):
    with DB_LOCK, _connect() as db:
        row = db.execute("SELECT id,status,reply,created_at,updated_at FROM commands WHERE id=? AND user_id=?",
                         (command_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Command not found.")
    return dict(row)


@app.get("/api/agent/poll")
def poll_agent(
    agent: dict = Depends(require_agent),
    wait_seconds: int = Query(default=18, ge=0, le=25),
    active_ids: str = Query(default="", max_length=1200),
):
    # Active command IDs act as a lease heartbeat. Stale running tasks can be reclaimed
    # after an agent crash, while commands that are genuinely still executing are kept.
    active = []
    for candidate in active_ids.split(",")[:25]:
        try:
            active.append(str(uuid.UUID(candidate)))
        except (ValueError, AttributeError):
            continue
    deadline = time.monotonic() + wait_seconds
    with DB_LOCK, _connect() as db:
        db.execute("UPDATE devices SET last_seen=? WHERE id=?", (time.time(), agent["id"]))
        if active:
            placeholders = ",".join("?" for _ in active)
            db.execute(f"UPDATE commands SET updated_at=? WHERE device_id=? AND status='running' AND id IN ({placeholders})",
                       (time.time(), agent["id"], *active))
    while True:
        now = time.time()
        with DB_LOCK, _connect() as db:
            exclusion = ""
            exclusion_params: list[str] = []
            if active:
                placeholders = ",".join("?" for _ in active)
                exclusion = f"AND id NOT IN ({placeholders})"
                exclusion_params = active
            task = db.execute(f"""UPDATE commands SET status='running',device_id=?,updated_at=?
                                WHERE id=(SELECT id FROM commands WHERE user_id=? AND device_id=?
                                          AND (status='queued' OR (status='running' AND updated_at < ?))
                                          {exclusion}
                                          ORDER BY created_at LIMIT 1)
                                  AND (status='queued' OR (status='running' AND updated_at < ?))
                                RETURNING id,command""",
                              (agent["id"], now, agent["user_id"], agent["id"], now - 180,
                               *exclusion_params, now - 180)).fetchone()
            if task:
                return {"task": {"id": task["id"], "command": task["command"]}}
        if time.monotonic() >= deadline:
            return {"task": None}
        time.sleep(1)


class AgentResult(BaseModel):
    command_id: str = Field(min_length=1, max_length=64)
    reply: str = Field(max_length=8000)
    ok: bool = True


@app.post("/api/agent/result")
def post_agent_result(payload: AgentResult, agent: dict = Depends(require_agent)):
    with DB_LOCK, _connect() as db:
        cur = db.execute("""UPDATE commands SET status=?,reply=?,updated_at=?
                            WHERE id=? AND device_id=? AND user_id=? AND status='running'""",
                         ("completed" if payload.ok else "failed", payload.reply, time.time(),
                          payload.command_id, agent["id"], agent["user_id"]))
    if cur.rowcount == 0:
        raise HTTPException(404, "Command is not assigned to this device.")
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html", media_type="text/html")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(WEB_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(WEB_DIR / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/clara-icon.svg")
def icon():
    return FileResponse(WEB_DIR / "clara-icon.svg", media_type="image/svg+xml")


@app.get("/clara-icon-192.png")
def icon_192():
    return FileResponse(WEB_DIR / "clara-icon-192.png", media_type="image/png")


@app.get("/clara-icon-512.png")
def icon_512():
    return FileResponse(WEB_DIR / "clara-icon-512.png", media_type="image/png")
