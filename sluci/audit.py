"""Audit trust services: hash-chained, Ed25519-signed events with a separate signing service,
a second store (mirror) and external anchors.

The registry code calls Signer.sign() and never reads the private key. The verifier in
tools/verify_audit.py needs only the public key, so independent oversight can check the
evidence without trusting the operator.
"""
import hashlib
import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from . import config, db

GENESIS = "0" * 64


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Signer:
    """Signing service boundary. Key custody sits here, apart from registry operations."""

    def __init__(self, key_path=None):
        self._path = key_path or config.SIGNING_KEY_PATH
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        if os.path.exists(self._path):
            with open(self._path, "rb") as f:
                self._key = serialization.load_pem_private_key(f.read(), password=None)
        else:
            self._key = ed25519.Ed25519PrivateKey.generate()
            pem = self._key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption())
            fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(pem)

    def sign(self, data: bytes) -> str:
        return self._key.sign(data).hex()

    @property
    def public_hex(self) -> str:
        raw = self._key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        return raw.hex()


def canonical(ev: dict) -> bytes:
    body = {k: ev[k] for k in ("seq", "ts", "actor", "operation", "subject", "detail", "prev_hash")}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


class Mirror:
    """Second audit store. Delivery runs after the registry commit; a failed delivery leaves a gap
    that the verifier reports."""

    def __init__(self, path=None):
        self.path = path or config.AUDIT_MIRROR_PATH
        self.fail_next = 0          # test hook: number of deliveries to drop
        self._lock = threading.Lock()
        conn = db.connect(self.path)
        conn.execute("""CREATE TABLE IF NOT EXISTS audit_events(
            seq INTEGER PRIMARY KEY, ts TEXT, actor TEXT, operation TEXT, subject TEXT, detail TEXT,
            prev_hash TEXT, hash TEXT, signature TEXT)""")
        conn.close()

    def deliver(self, events):
        for ev in events:
            with self._lock:
                if self.fail_next > 0:
                    self.fail_next -= 1
                    continue
            try:
                conn = db.connect(self.path)
                conn.execute("INSERT OR IGNORE INTO audit_events VALUES(?,?,?,?,?,?,?,?,?)",
                             (ev["seq"], ev["ts"], ev["actor"], ev["operation"], ev["subject"],
                              ev["detail"], ev["prev_hash"], ev["hash"], ev["signature"]))
                conn.close()
            except sqlite3.Error:
                pass


class AuditLog:
    def __init__(self, signer: Signer, mirror: Mirror):
        self.signer = signer
        self.mirror = mirror

    def append(self, conn, actor, operation, subject, detail=None):
        """Call inside the registry transaction so the event commits atomically with the state change."""
        row = conn.execute("SELECT seq, hash FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
        seq = (row["seq"] + 1) if row else 1
        prev = row["hash"] if row else GENESIS
        ev = {"seq": seq, "ts": now_iso(), "actor": actor, "operation": operation, "subject": subject or "",
              "detail": json.dumps(detail or {}, sort_keys=True, separators=(",", ":")), "prev_hash": prev}
        ev["hash"] = hashlib.sha256(canonical(ev)).hexdigest()
        ev["signature"] = self.signer.sign(bytes.fromhex(ev["hash"]))
        conn.execute("INSERT INTO audit_events(seq,ts,actor,operation,subject,detail,prev_hash,hash,signature) "
                     "VALUES(?,?,?,?,?,?,?,?,?)",
                     (ev["seq"], ev["ts"], ev["actor"], ev["operation"], ev["subject"], ev["detail"],
                      ev["prev_hash"], ev["hash"], ev["signature"]))
        return ev

    def anchor(self):
        with db.read() as conn:
            row = conn.execute("SELECT seq, hash, signature FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
        if not row:
            return None
        rec = {"ts": now_iso(), "seq": row["seq"], "hash": row["hash"], "head_signature": row["signature"]}
        with open(config.ANCHOR_PATH, "a") as f:
            f.write(json.dumps(rec) + "\n")
        return rec


def verify(primary_path, mirror_path, public_hex, anchor_path=None):
    """Independent integrity check. Authenticity (signatures), integrity (hash chain), completeness
    (sequence gaps, mirror agreement) and anchor agreement are reported separately."""
    pub = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_hex))
    rep = {"events": 0, "head_seq": 0, "authentic": True, "chain_intact": True, "sequence_gaps": [],
           "mirror_missing": [], "mirror_mismatch": [], "bad_signatures": [], "chain_breaks": [],
           "anchors_checked": 0, "anchor_mismatch": []}
    conn = db.connect(primary_path)
    rows = conn.execute("SELECT * FROM audit_events ORDER BY seq").fetchall()
    conn.close()
    prev_hash, prev_seq = GENESIS, 0
    by_seq = {}
    for r in rows:
        ev = dict(r)
        by_seq[ev["seq"]] = ev
        rep["events"] += 1
        rep["head_seq"] = ev["seq"]
        if ev["seq"] != prev_seq + 1:
            rep["sequence_gaps"].extend(range(prev_seq + 1, ev["seq"]))
        if ev["prev_hash"] != prev_hash:
            rep["chain_intact"] = False
            rep["chain_breaks"].append(ev["seq"])
        if hashlib.sha256(canonical(ev)).hexdigest() != ev["hash"]:
            rep["chain_intact"] = False
            rep["chain_breaks"].append(ev["seq"])
        try:
            pub.verify(bytes.fromhex(ev["signature"]), bytes.fromhex(ev["hash"]))
        except Exception:
            rep["authentic"] = False
            rep["bad_signatures"].append(ev["seq"])
        prev_hash, prev_seq = ev["hash"], ev["seq"]
    if mirror_path and os.path.exists(mirror_path):
        mc = db.connect(mirror_path)
        mrows = {r["seq"]: dict(r) for r in mc.execute("SELECT * FROM audit_events")}
        mc.close()
        for seq, ev in by_seq.items():
            m = mrows.get(seq)
            if m is None:
                rep["mirror_missing"].append(seq)
            elif m["hash"] != ev["hash"]:
                rep["mirror_mismatch"].append(seq)
        for seq in mrows:
            if seq not in by_seq:
                rep["sequence_gaps"].append(seq) if seq not in rep["sequence_gaps"] else None
    if anchor_path and os.path.exists(anchor_path):
        with open(anchor_path) as f:
            for line in f:
                a = json.loads(line)
                rep["anchors_checked"] += 1
                ev = by_seq.get(a["seq"])
                if ev is None or ev["hash"] != a["hash"]:
                    rep["anchor_mismatch"].append(a["seq"])
    rep["ok"] = (rep["authentic"] and rep["chain_intact"] and not rep["sequence_gaps"]
                 and not rep["mirror_missing"] and not rep["mirror_mismatch"] and not rep["anchor_mismatch"])
    return rep
