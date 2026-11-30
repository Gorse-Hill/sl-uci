"""Request authentication: per-principal HMAC signatures with timestamp, nonce replay protection,
and rate limiting. Principal secrets are wrapped with a master key (stand-in for HSM/KMS)."""
import hashlib
import hmac
import os
import secrets
import threading
import time

from cryptography.fernet import Fernet

from . import config, db
from .audit import now_iso
from .service import SluciError


def _fernet():
    os.makedirs(config.DATA_DIR, exist_ok=True)
    if not os.path.exists(config.MASTER_KEY_PATH):
        fd = os.open(config.MASTER_KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    with open(config.MASTER_KEY_PATH, "rb") as f:
        return Fernet(f.read())


def create_principal(conn, role, institution_id=None, kid=None):
    kid = kid or ("%s_%s" % (role[:3], secrets.token_hex(4)))
    secret = secrets.token_hex(32)
    conn.execute("INSERT INTO principals(kid,role,institution_id,secret_enc,status,created) VALUES(?,?,?,?,?,?)",
                 (kid, role, institution_id, _fernet().encrypt(secret.encode()), "active", now_iso()))
    return kid, secret


def canonical_request(method, path_qs, ts, nonce, body: bytes):
    return "\n".join([method.upper(), path_qs, str(ts), nonce, hashlib.sha256(body).hexdigest()])


def sign(secret, method, path_qs, ts, nonce, body: bytes):
    return hmac.new(secret.encode(), canonical_request(method, path_qs, ts, nonce, body).encode(),
                    hashlib.sha256).hexdigest()


_buckets = {}
_lock = threading.Lock()


def _rate_limit(kid):
    minute = int(time.time() // 60)
    with _lock:
        win, count = _buckets.get(kid, (minute, 0))
        if win != minute:
            win, count = minute, 0
        count += 1
        _buckets[kid] = (win, count)
    if count > config.RATE_LIMIT_PER_MIN:
        raise SluciError("RATE_LIMITED", "Rate limit of %d requests per minute reached" % config.RATE_LIMIT_PER_MIN, 429)


def reset_rate_limits():
    with _lock:
        _buckets.clear()


def authenticate(req, roles):
    kid = req.headers.get("X-Key-Id")
    ts = req.headers.get("X-Timestamp", "")
    nonce = req.headers.get("X-Nonce", "")
    sig = req.headers.get("X-Signature", "")
    if not (kid and ts and nonce and sig):
        raise SluciError("AUTH_REQUIRED", "X-Key-Id, X-Timestamp, X-Nonce and X-Signature headers are required", 401)
    try:
        tsf = float(ts)
    except ValueError:
        raise SluciError("BAD_TIMESTAMP", "X-Timestamp is Unix seconds", 401)
    if abs(time.time() - tsf) > config.CLOCK_SKEW_SECONDS:
        raise SluciError("REQUEST_EXPIRED", "Request timestamp is outside the accepted window", 401)
    with db.read() as conn:
        row = conn.execute("SELECT * FROM principals WHERE kid=?", (kid,)).fetchone()
    if not row or row["status"] != "active":
        raise SluciError("AUTH_FAILED", "Unknown or inactive key", 401)
    secret = _fernet().decrypt(row["secret_enc"]).decode()
    path_qs = req.full_path.rstrip("?") if req.query_string else req.path
    expected = sign(secret, req.method, path_qs, ts, nonce, req.get_data())
    if not hmac.compare_digest(expected, sig):
        raise SluciError("AUTH_FAILED", "Signature check failed", 401)
    if row["role"] not in roles:
        raise SluciError("FORBIDDEN", "This key's role cannot use this endpoint", 403)
    try:
        with db.tx() as conn:
            conn.execute("DELETE FROM nonces WHERE ts<?", (time.time() - 2 * config.CLOCK_SKEW_SECONDS,))
            conn.execute("INSERT INTO nonces(nonce,ts) VALUES(?,?)", (kid + ":" + nonce, time.time()))
    except Exception as e:
        if "UNIQUE" in str(e) or "constraint" in str(e).lower():
            raise SluciError("REPLAY_DETECTED", "Nonce already used", 401)
        raise
    _rate_limit(kid)
    return {"kid": kid, "role": row["role"], "institution_id": row["institution_id"]}
