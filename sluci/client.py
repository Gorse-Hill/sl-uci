"""Institution-side helpers: local tokenisation and a signed API client.

The local reference (a file number, a record key) is turned into a keyed token inside the
institution. Only the token reaches SL-UCI services."""
import hashlib
import hmac
import json
import secrets
import time

from . import auth


def purpose_key(token_key: str, purpose: str) -> bytes:
    """Per-purpose tokenising key (ADR-04): the same local record yields unrelated tokens under different purposes."""
    return hmac.new(token_key.encode(), ("purpose:" + purpose).encode(), hashlib.sha256).digest()


def tokenise(token_key: str, local_ref: str, purpose: str) -> str:
    digest = hmac.new(purpose_key(token_key, purpose), local_ref.encode(), hashlib.sha256).hexdigest()
    return "TK-" + digest[:32].upper()


class Client:
    """Signed client. `transport` is a Flask test client or any object with open(path, method, data, headers)."""

    def __init__(self, transport, kid, secret, base=""):
        self.t, self.kid, self.secret, self.base = transport, kid, secret, base

    def _headers(self, method, path, body: bytes, extra=None):
        ts, nonce = str(int(time.time())), secrets.token_hex(12)
        h = {"X-Key-Id": self.kid, "X-Timestamp": ts, "X-Nonce": nonce,
             "X-Signature": auth.sign(self.secret, method, path, ts, nonce, body), "Content-Type": "application/json"}
        h.update(extra or {})
        return h

    def request(self, method, path, payload=None, headers=None):
        body = json.dumps(payload).encode() if payload is not None else b""
        h = self._headers(method, path, body, headers)
        r = self.t.open(self.base + path, method=method, data=body, headers=h)
        return r.status_code, r.get_json()

    def post(self, path, payload=None, **kw):
        return self.request("POST", path, payload or {}, kw.get("headers"))

    def get(self, path):
        return self.request("GET", path)
