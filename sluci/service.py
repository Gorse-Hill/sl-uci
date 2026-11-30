"""SL-UCI registry service: assignment, lookup, lifecycle, purpose enforcement, accreditation,
correction/dispute/duplicate cases. Every state change commits together with its audit event."""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from . import config, db, identifiers
from .audit import AuditLog, Mirror, Signer, now_iso, verify

ASSOC_BASES = {"holder_presented_uci", "document_checked", "local_mapping_confirmed"}
DUP_METHODS = {"local_register_search", "presented_uci_checked", "local_mapping_found_none", "manual_review"}
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?Z?)?$")
TOKEN_RE = re.compile(r"^TK-[0-9A-F]{16,64}$")
PURPOSE_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")


class SluciError(Exception):
    def __init__(self, code, message, http=400):
        super().__init__(message)
        self.code, self.message, self.http = code, message, http


ALLOWED_FIELDS = {
    "assign": {"purpose", "token", "provisional", "local_duplicate_check_completed", "intake_evidence"},
    "match": {"purpose", "token"},
    "link": {"purpose", "token", "uci", "association_basis"},
    "validate": {"purpose", "uci"},
    "case_open": {"uci", "kind", "detail", "other_uci"},
}


def intake_sufficiency(name_part_count, birth_year_present):
    """How much evidence the institution held when it issued. Counts only: the registry never sees names.
    Measured in tools/rnd/experiment6.py: collecting the missing items at issue cuts sparse-record false candidates from 0.36 to 0.05 per record."""
    collect = []
    if name_part_count < 3:
        collect.append("third_name_part")
    if not birth_year_present:
        collect.append("birth_year")
    full = name_part_count >= 3 and birth_year_present
    adequate = (name_part_count >= 3) or (birth_year_present and name_part_count >= 2)
    return {"level": "complete" if full else ("adequate" if adequate else "sparse"), "collect": collect}


def check_body(op, body):
    """Service-boundary check: raw local record keys and sectoral payloads are rejected."""
    if not isinstance(body, dict):
        raise SluciError("BAD_REQUEST", "JSON object expected")
    bad = sorted(k for k in body if k.lower() in config.FORBIDDEN_FIELDS)
    if bad:
        raise SluciError("RAW_DATA_REJECTED",
                         "Fields %s carry raw local keys or sectoral data. Send an institution-generated token." % bad, 422)
    unknown = sorted(set(body) - ALLOWED_FIELDS[op])
    if unknown:
        raise SluciError("UNKNOWN_FIELD", "Unknown fields: %s" % unknown, 422)
    if "token" in body and not (isinstance(body["token"], str) and TOKEN_RE.match(body["token"])):
        raise SluciError("BAD_TOKEN", "token must match TK-<16 to 64 uppercase hex characters>", 422)
    if "purpose" in body and not (isinstance(body["purpose"], str) and PURPOSE_RE.match(body["purpose"])):
        raise SluciError("BAD_PURPOSE", "purpose must be a purpose-catalogue code", 422)
    if "association_basis" in body and body["association_basis"] not in ASSOC_BASES:
        raise SluciError("BAD_ASSOCIATION_BASIS", "association_basis is one of %s" % ", ".join(sorted(ASSOC_BASES)), 422)
    if "local_duplicate_check_completed" in body:
        a = body["local_duplicate_check_completed"]
        if (not isinstance(a, dict) or set(a) - {"method", "completed_at", "procedure_ref"}
                or a.get("method") not in DUP_METHODS or not isinstance(a.get("completed_at"), str)
                or not TS_RE.match(a["completed_at"]) or not isinstance(a.get("procedure_ref"), str)
                or not 1 <= len(a["procedure_ref"]) <= 120):
            raise SluciError("BAD_DUPLICATE_CHECK", "local_duplicate_check_completed carries method (%s), completed_at and procedure_ref" % ", ".join(sorted(DUP_METHODS)), 422)
    if "intake_evidence" in body:
        ie = body["intake_evidence"]
        if (not isinstance(ie, dict) or set(ie) - {"name_part_count", "birth_year_present"}
                or not isinstance(ie.get("name_part_count"), int) or isinstance(ie.get("name_part_count"), bool)
                or not 0 <= ie["name_part_count"] <= 10 or not isinstance(ie.get("birth_year_present"), bool)):
            raise SluciError("BAD_INTAKE_EVIDENCE", "intake_evidence carries name_part_count (0 to 10) and birth_year_present (true or false) and no names", 422)
    if "detail" in body and (not isinstance(body["detail"], str) or len(body["detail"]) > 500):
        raise SluciError("BAD_DETAIL", "detail is text of up to 500 characters", 422)
    return body


COVERAGE = "caller linkages held under this purpose"
CORRECTION_ROUTE = "Review by a person before any adverse use. Correction: open a case through your institution or the redress channel."


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _ts():
    return now_iso()


class Registry:
    def __init__(self):
        db.init()
        self.signer = Signer()
        self.mirror = Mirror()
        self.audit = AuditLog(self.signer, self.mirror)

    # ------------------------------------------------------------------ policy
    def decide(self, conn, principal, op, purpose_code):
        inst = conn.execute("SELECT * FROM institutions WHERE id=?", (principal["institution_id"],)).fetchone()
        if not inst:
            raise SluciError("NOT_ACCREDITED", "Institution is not registered", 403)
        if inst["status"] != "active":
            raise SluciError("ACCREDITATION_SUSPENDED", "Accreditation is %s" % inst["status"], 403)
        if inst["accredited_until"] < datetime.now(timezone.utc).strftime("%Y-%m-%d"):
            raise SluciError("ACCREDITATION_EXPIRED", "Accreditation expired %s" % inst["accredited_until"], 403)
        if op not in json.loads(inst["operations"]):
            raise SluciError("OPERATION_NOT_PERMITTED", "Operation '%s' is not in the accreditation" % op, 403)
        if purpose_code is None:
            return inst, None
        if purpose_code not in json.loads(inst["purposes"]):
            raise SluciError("PURPOSE_NOT_PERMITTED", "Purpose '%s' is not in the accreditation" % purpose_code, 403)
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pur = conn.execute("""SELECT * FROM purposes WHERE code=? AND status='active' AND effective_from<=?
                              AND (effective_to IS NULL OR effective_to>=?) ORDER BY version DESC LIMIT 1""",
                           (purpose_code, today, today)).fetchone()
        if not pur:
            known = conn.execute("SELECT 1 FROM purposes WHERE code=?", (purpose_code,)).fetchone()
            raise SluciError("PURPOSE_NOT_EFFECTIVE" if known else "PURPOSE_INACTIVE",
                             "Purpose '%s' has no active catalogue version in its effective period" % purpose_code, 403)
        if op not in json.loads(pur["operations"]):
            raise SluciError("OPERATION_NOT_IN_PURPOSE", "Purpose '%s' does not cover '%s'" % (purpose_code, op), 403)
        return inst, pur

    def _log_request(self, conn, inst_id, op, purpose, result, uci=None):
        conn.execute("INSERT INTO requests(ts,institution_id,operation,purpose,result,uci) VALUES(?,?,?,?,?,?)",
                     (_ts(), inst_id, op, purpose, result, uci))

    def _finish(self, events):
        self.mirror.deliver(events)

    def _deny(self, principal, op, purpose, err):
        """Denials are audited and logged in their own transaction."""
        with db.tx() as conn:
            ev = self.audit.append(conn, principal["kid"], op + ".denied", purpose or "",
                                   {"code": err.code, "institution": principal.get("institution_id")})
            self._log_request(conn, principal.get("institution_id"), op, purpose, "denied")
        self._finish([ev])

    # ------------------------------------------------------------- lookup views
    def _resolve(self, conn, uci):
        row = conn.execute("SELECT * FROM ucis WHERE uci=?", (uci,)).fetchone()
        alias_of = None
        seen = 0
        while row and row["merged_into"] and seen < 8:
            alias_of = alias_of or row["uci"]
            row = conn.execute("SELECT * FROM ucis WHERE uci=?", (row["merged_into"],)).fetchone()
            seen += 1
        return row, alias_of

    def _view(self, row, alias_of=None, outcome=None):
        out = {"uci": row["uci"], "status": row["status"], "profile": row["profile"]}
        if outcome:
            out["outcome"] = outcome
        if alias_of:
            out["alias_of"] = alias_of
        if row["hold"]:
            out["hold"] = True
            out["advisory"] = "Reference is under review. Continue the service through the local process."
        return out

    # --------------------------------------------------------------- operations
    def assign(self, principal, body, idem_key=None):
        body = check_body("assign", body)
        for k in ("purpose", "token"):
            if k not in body:
                raise SluciError("BAD_REQUEST", "'%s' is required" % k, 422)
        purpose, token = body["purpose"], body["token"]
        thash = token_hash(token)
        try:
            with db.tx() as conn:
                if idem_key:
                    prev = conn.execute("SELECT response FROM idempotency WHERE kid=? AND key=?",
                                        (principal["kid"], idem_key)).fetchone()
                    if prev:
                        return dict(json.loads(prev["response"]), replayed=True)
                inst, pur = self.decide(conn, principal, "assign", purpose)
                provisional = bool(body.get("provisional"))
                if provisional and not pur["provisional_allowed"]:
                    raise SluciError("PROVISIONAL_NOT_AUTHORISED", "Purpose does not authorise provisional UCIs", 403)
                link = conn.execute("SELECT uci, migrated_from FROM linkages WHERE institution_id=? AND purpose_code=? AND token_hash=?",
                                    (inst["id"], purpose, thash)).fetchone()
                if link:
                    row, alias = self._resolve(conn, link["uci"])
                    alias = alias or link["migrated_from"]
                    resp = self._view(row, alias, "existing")
                    ev = self.audit.append(conn, principal["kid"], "assign.existing", row["uci"],
                                           {"institution": inst["id"], "purpose": purpose, "token": thash[:8]})
                    self._log_request(conn, inst["id"], "assign", purpose, "existing", row["uci"])
                else:
                    att = body.get("local_duplicate_check_completed")
                    if not att:
                        raise SluciError("LOCAL_DUPLICATE_CHECK_MISSING",
                                         "Issuing a new UCI records local_duplicate_check_completed (method, completed_at, procedure_ref). "
                                         "It states that the institution's own check ran; it does not show that no UCI exists elsewhere.", 422)
                    now = _ts()
                    for _ in range(5):
                        uci = identifiers.generate()
                        try:
                            conn.execute("INSERT INTO ucis(uci,profile,status,hold,created,updated) VALUES(?,?,?,?,?,?)",
                                         (uci, identifiers.ACTIVE_PROFILE, "provisional" if provisional else "active", 0, now, now))
                            break
                        except sqlite3.IntegrityError:
                            continue
                    else:
                        raise SluciError("ASSIGNMENT_FAILED", "Could not allocate a unique identifier", 503)
                    conn.execute("INSERT INTO linkages(uci,institution_id,purpose_code,token_hash,created,attestation) VALUES(?,?,?,?,?,?)",
                                 (uci, inst["id"], purpose, thash, now, json.dumps(att, sort_keys=True)))
                    row = conn.execute("SELECT * FROM ucis WHERE uci=?", (uci,)).fetchone()
                    resp = self._view(row, None, "issued")
                    ie = body.get("intake_evidence")
                    if ie:
                        resp["intake"] = intake_sufficiency(ie["name_part_count"], ie["birth_year_present"])
                        conn.execute("UPDATE linkages SET attestation=? WHERE uci=? AND institution_id=? AND purpose_code=? AND token_hash=?",
                                     (json.dumps(dict(att, intake=resp["intake"]["level"]), sort_keys=True), uci, inst["id"], purpose, thash))
                    ev = self.audit.append(conn, principal["kid"], "assign.issued", uci,
                                           {"institution": inst["id"], "purpose": purpose, "token": thash[:8],
                                            "intake_level": resp.get("intake", {}).get("level"),
                                            "profile": identifiers.ACTIVE_PROFILE, "local_check": att["method"],
                                            "procedure_ref": att["procedure_ref"], "check_completed_at": att["completed_at"]})
                    self._log_request(conn, inst["id"], "assign", purpose, "issued", uci)
                if idem_key:
                    conn.execute("INSERT INTO idempotency(kid,key,response,ts) VALUES(?,?,?,?)",
                                 (principal["kid"], idem_key, json.dumps(resp), _ts()))
        except SluciError as e:
            if e.code not in ("BAD_REQUEST",):
                self._deny(principal, "assign", purpose, e)
            raise
        self._finish([ev])
        return resp

    def match(self, principal, body):
        body = check_body("match", body)
        for k in ("purpose", "token"):
            if k not in body:
                raise SluciError("BAD_REQUEST", "'%s' is required" % k, 422)
        purpose, thash = body["purpose"], token_hash(body["token"])
        try:
            with db.tx() as conn:
                inst, _ = self.decide(conn, principal, "match", purpose)
                link = conn.execute("SELECT uci, migrated_from FROM linkages WHERE institution_id=? AND purpose_code=? AND token_hash=?",
                                    (inst["id"], purpose, thash)).fetchone()
                if link:
                    row, alias = self._resolve(conn, link["uci"])
                    alias = alias or link["migrated_from"]
                    resp = dict(self._view(row, alias), match=True,
                                outcome="unable_to_determine" if row["hold"] else "match",
                                coverage=COVERAGE, human_review=True, correction_route=CORRECTION_ROUTE)
                    result, uci = "match", row["uci"]
                else:
                    resp, result, uci = {"match": False, "outcome": "no_match_within_coverage", "coverage": COVERAGE}, "no_match", None
                ev = self.audit.append(conn, principal["kid"], "match." + result, uci or "",
                                       {"institution": inst["id"], "purpose": purpose, "token": thash[:8]})
                self._log_request(conn, inst["id"], "match", purpose, result, uci)
        except SluciError as e:
            if e.code != "BAD_REQUEST":
                self._deny(principal, "match", purpose, e)
            raise
        self._finish([ev])
        return resp

    def link(self, principal, body):
        """An institution links its own token to a UCI it was given, within an authorised purpose."""
        body = check_body("link", body)
        for k in ("purpose", "token", "uci"):
            if k not in body:
                raise SluciError("BAD_REQUEST", "'%s' is required" % k, 422)
        purpose, thash, uci = body["purpose"], token_hash(body["token"]), identifiers.normalise(body["uci"])
        try:
            with db.tx() as conn:
                inst, _ = self.decide(conn, principal, "link", purpose)
                if not body.get("association_basis"):
                    raise SluciError("ASSOCIATION_BASIS_MISSING",
                                     "A valid UCI alone does not create a linkage. State the association_basis the institution established "
                                     "(%s); otherwise the institution reviews the association first." % ", ".join(sorted(ASSOC_BASES)), 422)
                row, alias = self._resolve(conn, uci) if identifiers.detect_profile(uci) else (None, None)
                if not row or row["status"] in ("retired", "suspended"):
                    raise SluciError("UCI_NOT_LINKABLE", "UCI is not valid for linking", 409)
                if row["hold"]:
                    raise SluciError("UCI_ON_HOLD", "UCI is under review; link request held", 409)
                conn.execute("INSERT OR IGNORE INTO linkages(uci,institution_id,purpose_code,token_hash,created,attestation) VALUES(?,?,?,?,?,?)",
                             (row["uci"], inst["id"], purpose, thash, _ts(), json.dumps({"association_basis": body["association_basis"]})))
                resp = dict(self._view(row, alias), linked=True)
                ev = self.audit.append(conn, principal["kid"], "link", row["uci"],
                                       {"institution": inst["id"], "purpose": purpose, "token": thash[:8],
                                        "association_basis": body["association_basis"]})
                self._log_request(conn, inst["id"], "link", purpose, "linked", row["uci"])
        except SluciError as e:
            if e.code != "BAD_REQUEST":
                self._deny(principal, "link", purpose, e)
            raise
        self._finish([ev])
        return resp

    def validate(self, principal, body):
        body = check_body("validate", body)
        for k in ("purpose", "uci"):
            if k not in body:
                raise SluciError("BAD_REQUEST", "'%s' is required" % k, 422)
        purpose, uci = body["purpose"], identifiers.normalise(str(body["uci"]))
        try:
            with db.tx() as conn:
                inst, _ = self.decide(conn, principal, "validate", purpose)
                prof = identifiers.detect_profile(uci)
                row = alias = None
                if prof:
                    row, alias = self._resolve(conn, uci)
                linked = bool(row) and conn.execute("SELECT 1 FROM linkages WHERE institution_id=? AND uci IN (?,?)",
                                                    (inst["id"], uci, row["uci"])).fetchone() is not None
                if not prof:
                    resp, result = {"valid": False, "reason": "syntax"}, "invalid"
                elif linked:
                    resp = {"valid": row["status"] in ("active", "provisional"), "status": row["status"], "profile": prof}
                    if alias:
                        resp["alias_of"] = alias
                    if row["hold"]:
                        resp["hold"] = True
                    result = "valid" if resp["valid"] else "invalid"
                else:
                    # ADR-03: outside the caller's own linkage every well-formed UCI gets one of two answers
                    # in one shape, so unknown, retired and suspended references look the same.
                    ok = bool(row) and not alias and row["status"] in ("active", "provisional")
                    resp = {"valid": ok, "outcome": "confirmed_active" if ok else "not_confirmed"}
                    result = "valid" if ok else "invalid"
                ev = self.audit.append(conn, principal["kid"], "validate." + result, uci,
                                       {"institution": inst["id"], "purpose": purpose})
                self._log_request(conn, inst["id"], "validate", purpose, result, uci if row else None)
        except SluciError as e:
            if e.code != "BAD_REQUEST":
                self._deny(principal, "validate", purpose, e)
            raise
        self._finish([ev])
        return resp

    def view_record(self, principal, uci):
        """Authorised view of a UCI for the operator: status, profile, timestamps, linkage counts only."""
        uci = identifiers.normalise(uci)
        with db.read() as conn:
            row = conn.execute("SELECT * FROM ucis WHERE uci=?", (uci,)).fetchone()
            if not row:
                raise SluciError("NOT_FOUND", "UCI not found", 404)
            n = conn.execute("SELECT COUNT(DISTINCT institution_id) c FROM linkages WHERE uci=?", (uci,)).fetchone()["c"]
            cases = conn.execute("SELECT id,kind,status,opened FROM cases WHERE uci=? ORDER BY id DESC", (uci,)).fetchall()
        return {"uci": row["uci"], "status": row["status"], "profile": row["profile"], "hold": bool(row["hold"]),
                "merged_into": row["merged_into"], "created": row["created"], "updated": row["updated"],
                "linked_institutions": n, "cases": [dict(c) for c in cases]}

    # -------------------------------------------------------- lifecycle & cases
    def set_status(self, principal, uci, new_status, reason=""):
        uci = identifiers.normalise(uci)
        with db.tx() as conn:
            row = conn.execute("SELECT * FROM ucis WHERE uci=?", (uci,)).fetchone()
            if not row:
                raise SluciError("NOT_FOUND", "UCI not found", 404)
            if new_status not in config.LIFECYCLE.get(row["status"], set()):
                raise SluciError("BAD_TRANSITION", "%s -> %s is not an approved lifecycle transition" % (row["status"], new_status), 409)
            conn.execute("UPDATE ucis SET status=?, updated=? WHERE uci=?", (new_status, _ts(), uci))
            ev = self.audit.append(conn, principal["kid"], "lifecycle.%s" % new_status, uci,
                                   {"from": row["status"], "reason": reason[:200]})
        self._finish([ev])
        return self.view_record(principal, uci)

    def open_case(self, principal, body):
        body = check_body("case_open", body)
        for k in ("uci", "kind", "detail"):
            if k not in body:
                raise SluciError("BAD_REQUEST", "'%s' is required" % k, 422)
        if body["kind"] not in ("correction", "dispute", "duplicate"):
            raise SluciError("BAD_REQUEST", "kind is correction, dispute or duplicate", 422)
        uci = identifiers.normalise(body["uci"])
        other = identifiers.normalise(body["other_uci"]) if body.get("other_uci") else None
        if body["kind"] == "duplicate" and not other:
            raise SluciError("BAD_REQUEST", "duplicate cases name the other_uci", 422)
        with db.tx() as conn:
            row = conn.execute("SELECT * FROM ucis WHERE uci=?", (uci,)).fetchone()
            if not row:
                raise SluciError("NOT_FOUND", "UCI not found", 404)
            if principal["role"] == "institution":
                owned = conn.execute("SELECT 1 FROM linkages WHERE uci=? AND institution_id=?",
                                     (uci, principal["institution_id"])).fetchone()
                if not owned:
                    raise SluciError("NOT_FOUND", "UCI not found", 404)
                self.decide(conn, principal, "case_open", None)
            if other and not conn.execute("SELECT 1 FROM ucis WHERE uci=?", (other,)).fetchone():
                raise SluciError("NOT_FOUND", "other_uci not found", 404)
            cur = conn.execute("INSERT INTO cases(uci,kind,status,opened_by,detail,other_uci,opened) VALUES(?,?,?,?,?,?,?)",
                               (uci, body["kind"], "open", principal["kid"], body["detail"], other, _ts()))
            case_id = cur.lastrowid
            if body["kind"] in ("dispute", "duplicate"):
                conn.execute("UPDATE ucis SET hold=1, updated=? WHERE uci IN (?,?)", (_ts(), uci, other or uci))
            ev = self.audit.append(conn, principal["kid"], "case.opened", uci,
                                   {"case": case_id, "kind": body["kind"], "other": other})
            self._log_request(conn, principal.get("institution_id"), "case_open", None, body["kind"], uci)
        self._finish([ev])
        return {"case_id": case_id, "status": "open", "hold": body["kind"] in ("dispute", "duplicate")}

    def _any_purpose(self, conn, principal):
        inst = conn.execute("SELECT purposes FROM institutions WHERE id=?", (principal["institution_id"],)).fetchone()
        ps = json.loads(inst["purposes"]) if inst else []
        return ps[0] if ps else "none"

    def _release_hold(self, conn, uci):
        if uci and not conn.execute(
                "SELECT 1 FROM cases WHERE status='open' AND kind IN ('dispute','duplicate') AND (uci=? OR other_uci=?)",
                (uci, uci)).fetchone():
            conn.execute("UPDATE ucis SET hold=0, updated=? WHERE uci=?", (_ts(), uci))

    def resolve_case(self, principal, case_id, action, new_status=None, note="", survivor=None, override_reason=""):
        with db.read() as conn0:
            c0 = conn0.execute("SELECT uci, opened_by, status FROM cases WHERE id=?", (case_id,)).fetchone()
        if c0 and c0["status"] == "open" and c0["opened_by"] == principal["kid"]:
            blocked = SluciError("SELF_APPROVAL_BLOCKED", "The person who opened a case does not decide it", 403)
            self._deny_case(principal, case_id, c0["uci"], blocked)
            raise blocked
        with db.tx() as conn:
            case = conn.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
            if not case:
                raise SluciError("NOT_FOUND", "Case not found", 404)
            if case["status"] != "open":
                raise SluciError("CASE_CLOSED", "Case is already closed", 409)
            row = conn.execute("SELECT * FROM ucis WHERE uci=?", (case["uci"],)).fetchone()
            prior = {"status": row["status"], "hold": row["hold"], "merged_into": row["merged_into"]}
            if action == "merge" and case["other_uci"]:
                o = conn.execute("SELECT status, hold, merged_into FROM ucis WHERE uci=?", (case["other_uci"],)).fetchone()
                prior["other"] = dict(o) if o else None
            if action == "status":
                if new_status not in config.LIFECYCLE.get(row["status"], set()):
                    raise SluciError("BAD_TRANSITION", "Not an approved lifecycle transition", 409)
                conn.execute("UPDATE ucis SET status=?, updated=? WHERE uci=?", (new_status, _ts(), case["uci"]))
            elif action == "merge":
                if case["kind"] != "duplicate" or not case["other_uci"]:
                    raise SluciError("BAD_REQUEST", "Merge applies to duplicate cases", 422)
                a, b = case["uci"], case["other_uci"]
                rule, why = self._survivor(conn, a, b)
                surv = rule
                if survivor:
                    if survivor not in (a, b):
                        raise SluciError("BAD_REQUEST", "survivor is one of the two references in the case", 422)
                    if survivor != rule:
                        if len((override_reason or "").strip()) < 10:
                            raise SluciError("OVERRIDE_REASON_MISSING", "Choosing a survivor other than the rule's result records a written reason (10+ characters)", 422)
                        surv, why = survivor, "override: " + override_reason.strip()[:300]
                retired = b if surv == a else a
                higher = self._higher_risk(conn, retired) or surv != rule
                approvals = json.loads(case["approvals"] or "[]")
                if principal["kid"] not in [x["kid"] for x in approvals]:
                    approvals.append({"kid": principal["kid"], "at": _ts(), "survivor": surv, "reason": why})
                need = 2 if higher else 1
                if len(approvals) < need:
                    conn.execute("UPDATE cases SET approvals=? WHERE id=?", (json.dumps(approvals), case_id))
                    ev = self.audit.append(conn, principal["kid"], "case.merge_first_approval", case["uci"],
                                           {"case": case_id, "survivor": surv, "retired": retired, "reason": why})
                    self._finish([ev])
                    return {"case_id": case_id, "status": "awaiting_second_review", "survivor": surv, "retired": retired,
                            "survivor_basis": why, "approvals": len(approvals), "approvals_needed": need}
                if any(x["survivor"] != surv for x in approvals):
                    raise SluciError("REVIEWERS_DISAGREE", "The two reviewers named different survivors; the case stays open", 409)
                conn.execute("UPDATE ucis SET merged_into=?, status='retired', updated=? WHERE uci=?", (surv, _ts(), retired))
                # migrate only validated linkages: held by an active institution under a purpose that is still active
                moved = [r["id"] for r in conn.execute("""SELECT l.id FROM linkages l JOIN institutions i ON i.id=l.institution_id
                         JOIN purposes p ON p.code=l.purpose_code AND p.status='active' WHERE l.uci=? AND i.status='active'""", (retired,))]
                for lid in moved:
                    conn.execute("UPDATE linkages SET uci=?, migrated_from=? WHERE id=?", (surv, retired, lid))
                prior["moved"] = moved
                held_by = {r["institution_id"] for r in conn.execute(
                    "SELECT institution_id FROM linkages WHERE uci IN (?,?) UNION SELECT institution_id FROM linkages WHERE migrated_from=?",
                    (retired, surv, retired))}
                for iid in held_by:
                    conn.execute("INSERT INTO notifications(institution_id,uci,kind,message,created) VALUES(?,?,?,?,?)",
                                 (iid, surv, "merge", "Reference %s was merged into %s after review. Linkages you hold continue under %s." % (retired, surv, surv), _ts()))
                conn.execute("UPDATE cases SET survivor=?, approvals=? WHERE id=?", (surv, json.dumps(approvals), case_id))
                prior["retired"] = retired
                new_status = None
                note = ("survivor %s: %s. " % (surv, why)) + (note or "")
            elif action != "no_change":
                raise SluciError("BAD_REQUEST", "action is no_change, status or merge", 422)
            conn.execute("UPDATE cases SET status='closed', resolution=?, prior_state=?, closed=? WHERE id=?",
                         (json.dumps({"action": action, "new_status": new_status, "note": note[:300]}),
                          json.dumps(prior), _ts(), case_id))
            self._release_hold(conn, case["uci"])
            self._release_hold(conn, case["other_uci"])
            ev = self.audit.append(conn, principal["kid"], "case.resolved", case["uci"],
                                   {"case": case_id, "action": action, "new_status": new_status})
        self._finish([ev])
        return {"case_id": case_id, "status": "closed", "action": action}

    def _deny_case(self, principal, case_id, uci, err):
        """The blocked self-approval is audited in its own transaction."""
        with db.tx() as conn2:
            ev = self.audit.append(conn2, principal["kid"], "case.self_approval_blocked", uci, {"case": case_id, "code": err.code})
        self._finish([ev])

    def deny_enumeration(self, principal, what):
        """DR-14: no operator route lists linkages or institutions per reference; the attempt is audited for monitoring."""
        err = SluciError("ENUMERATION_DENIED", "Listing linkages across institutions is not available to any role", 403)
        with db.tx() as conn:
            ev = self.audit.append(conn, principal["kid"], "enumeration.denied", what[:60], {"code": err.code})
        self._finish([ev])
        raise err

    def institution_exit(self, principal, inst_id):
        """DR-12: controlled export to the institution, access closed, audit and retention duties continue."""
        with db.tx() as conn:
            inst = conn.execute("SELECT * FROM institutions WHERE id=?", (inst_id,)).fetchone()
            if not inst:
                raise SluciError("NOT_FOUND", "Institution not found", 404)
            if inst["status"] == "exited":
                raise SluciError("ALREADY_EXITED", "Institution has already exited", 409)
            rows = conn.execute("SELECT uci, purpose_code, created FROM linkages WHERE institution_id=? ORDER BY id", (inst_id,)).fetchall()
            export = [dict(r) for r in rows]
            conn.execute("UPDATE institutions SET status='exited' WHERE id=?", (inst_id,))
            ev = self.audit.append(conn, principal["kid"], "accreditation.exited", inst_id,
                                   {"linkages_exported": len(export), "retention": "audit and linkage records follow the retention schedule"})
        self._finish([ev])
        return {"institution": inst_id, "status": "exited", "export": export, "export_count": len(export),
                "note": "Linkage records stay in the registry under the retention schedule. Access is closed."}

    def rekey(self, principal, body):
        """DR-13: replace the token for linkages after a key rotation, keeping the UCI association and the audit lineage."""
        if not isinstance(body, dict) or set(body) - {"purpose", "pairs"} or not isinstance(body.get("pairs"), list):
            raise SluciError("BAD_REQUEST", "rekey carries purpose and pairs [{old_token, new_token}]", 422)
        if not 1 <= len(body["pairs"]) <= 500:
            raise SluciError("BAD_REQUEST", "pairs holds 1 to 500 entries", 422)
        purpose = body.get("purpose")
        for pr in body["pairs"]:
            if not isinstance(pr, dict) or set(pr) != {"old_token", "new_token"} or not all(TOKEN_RE.match(str(pr[k])) for k in pr):
                raise SluciError("BAD_TOKEN", "each pair carries old_token and new_token in TK- format", 422)
        done = missing = conflict = 0
        with db.tx() as conn:
            inst, _ = self.decide(conn, principal, "link", purpose)
            for pr in body["pairs"]:
                oh, nh = token_hash(pr["old_token"]), token_hash(pr["new_token"])
                if conn.execute("SELECT 1 FROM linkages WHERE institution_id=? AND purpose_code=? AND token_hash=?", (inst["id"], purpose, nh)).fetchone():
                    conflict += 1
                    continue
                cur = conn.execute("UPDATE linkages SET token_hash=? WHERE institution_id=? AND purpose_code=? AND token_hash=?",
                                   (nh, inst["id"], purpose, oh))
                done += cur.rowcount
                missing += 0 if cur.rowcount else 1
            ev = self.audit.append(conn, principal["kid"], "rekey", inst["id"], {"purpose": purpose, "rekeyed": done, "missing": missing, "conflict": conflict})
            self._log_request(conn, inst["id"], "rekey", purpose, "linked", None)
        self._finish([ev])
        return {"rekeyed": done, "missing": missing, "conflict": conflict}

    def notifications(self, principal, mark_read=True):
        with db.tx() as conn:
            rows = conn.execute("SELECT id,uci,kind,message,created FROM notifications WHERE institution_id=? AND read=0 ORDER BY id",
                                (principal["institution_id"],)).fetchall()
            if mark_read and rows:
                conn.execute("UPDATE notifications SET read=1 WHERE institution_id=? AND read=0", (principal["institution_id"],))
        return {"notifications": [dict(r) for r in rows]}

    def _survivor(self, conn, a, b):
        """ADR-06 survivor rule: more validated active purpose linkages wins; a tie goes to the earlier issue date."""
        def n(u):
            return conn.execute("SELECT COUNT(DISTINCT purpose_code) c FROM linkages WHERE uci=?", (u,)).fetchone()["c"]
        na, nb = n(a), n(b)
        if na != nb:
            return (a, "%d active purpose linkages against %d" % (na, nb)) if na > nb else (b, "%d active purpose linkages against %d" % (nb, na))
        ca = conn.execute("SELECT created FROM ucis WHERE uci=?", (a,)).fetchone()["created"]
        cb = conn.execute("SELECT created FROM ucis WHERE uci=?", (b,)).fetchone()["created"]
        return (a, "equal linkages, earlier issue date") if (ca, a) <= (cb, b) else (b, "equal linkages, earlier issue date")

    def _higher_risk(self, conn, retired):
        """Higher-risk merge (ADR-06): the retiring reference carries linkages held by two or more institutions."""
        return conn.execute("SELECT COUNT(DISTINCT institution_id) c FROM linkages WHERE uci=?", (retired,)).fetchone()["c"] >= 2

    def rollback_merge(self, principal, case_id):
        with db.tx() as conn:
            case = conn.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
            res = json.loads(case["resolution"]) if case and case["resolution"] else {}
            if not case or case["status"] != "closed" or res.get("action") != "merge":
                raise SluciError("NOT_ROLLBACKABLE", "Only a closed merge case can be rolled back", 409)
            closed = datetime.strptime(case["closed"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - closed > timedelta(days=config.DISPUTE_WINDOW_DAYS):
                raise SluciError("WINDOW_CLOSED", "Dispute window of %d days has passed" % config.DISPUTE_WINDOW_DAYS, 409)
            prior = json.loads(case["prior_state"])
            for lid in prior.get("moved", []):
                conn.execute("UPDATE linkages SET uci=?, migrated_from=NULL WHERE id=?", (prior["retired"], lid))
            target = prior.get("retired", case["uci"])
            conn.execute("UPDATE ucis SET merged_into=?, status=?, updated=? WHERE uci=?",
                         (prior["merged_into"] if target == case["uci"] else (prior.get("other") or {}).get("merged_into"),
                          prior["status"] if target == case["uci"] else (prior.get("other") or {}).get("status", "active"), _ts(), target))
            conn.execute("UPDATE cases SET status='rolled_back' WHERE id=?", (case_id,))
            ev = self.audit.append(conn, principal["kid"], "case.merge_rolled_back", case["uci"], {"case": case_id})
        self._finish([ev])
        return {"case_id": case_id, "status": "rolled_back", "uci": case["uci"]}

    def set_institution_status(self, principal, inst_id, status):
        if status not in ("active", "suspended"):
            raise SluciError("BAD_REQUEST", "status is active or suspended", 422)
        with db.tx() as conn:
            if not conn.execute("SELECT 1 FROM institutions WHERE id=?", (inst_id,)).fetchone():
                raise SluciError("NOT_FOUND", "Institution not found", 404)
            conn.execute("UPDATE institutions SET status=? WHERE id=?", (status, inst_id))
            ev = self.audit.append(conn, principal["kid"], "accreditation." + status, inst_id, {})
        self._finish([ev])
        return {"institution": inst_id, "status": status}

    # --------------------------------------------------------------- read models
    def stats(self):
        with db.read() as conn:
            by_status = {r["status"]: r["c"] for r in conn.execute("SELECT status, COUNT(*) c FROM ucis GROUP BY status")}
            issued = sum(by_status.values())
            matches = conn.execute("SELECT COUNT(*) c FROM requests WHERE operation='match'").fetchone()["c"]
            total_req = conn.execute("SELECT COUNT(*) c FROM requests").fetchone()["c"]
            open_cases = conn.execute("SELECT COUNT(*) c FROM cases WHERE status='open'").fetchone()["c"]
            since = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%S")
            recent = conn.execute("SELECT COUNT(*) c FROM requests WHERE ts>=?", (since,)).fetchone()["c"]
            errs = conn.execute("SELECT COUNT(*) c FROM requests WHERE ts>=? AND result IN ('error','rate_limited')", (since,)).fetchone()["c"]
        return {"ucis_issued": issued, "by_status": by_status, "match_requests": matches, "total_requests": total_req,
                "open_cases": open_cases, "request_success_24h": round(100.0 * (recent - errs) / recent, 1) if recent else 100.0,
                "version": config.VERSION}

    def recent_requests(self, limit=10):
        with db.read() as conn:
            rows = conn.execute("""SELECT r.ts, r.operation, r.purpose, r.result, r.uci, r.institution_id,
                                          COALESCE(i.name, r.institution_id, 'Operator') AS institution
                                   FROM requests r LEFT JOIN institutions i ON i.id=r.institution_id
                                   ORDER BY r.id DESC LIMIT ?""", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def cases(self, status=None):
        with db.read() as conn:
            q = "SELECT * FROM cases" + (" WHERE status=?" if status else "") + " ORDER BY id DESC LIMIT 200"
            rows = conn.execute(q, (status,) if status else ()).fetchall()
        return [dict(r) for r in rows]

    def institutions(self):
        with db.read() as conn:
            rows = conn.execute("SELECT * FROM institutions ORDER BY id").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["operations"] = json.loads(d["operations"])
            d["purposes"] = json.loads(d["purposes"])
            out.append(d)
        return out

    def purposes(self):
        with db.read() as conn:
            rows = conn.execute("SELECT * FROM purposes ORDER BY code, version").fetchall()
        return [dict(r, operations=json.loads(r["operations"])) for r in rows]

    def audit_events(self, after=0, limit=100):
        with db.read() as conn:
            rows = conn.execute("SELECT * FROM audit_events WHERE seq>? ORDER BY seq LIMIT ?", (after, limit)).fetchall()
        return [dict(r) for r in rows]

    def verify_audit(self):
        return verify(config.DB_PATH, config.AUDIT_MIRROR_PATH, self.signer.public_hex, config.ANCHOR_PATH)

    def system_status(self):
        out = []
        try:
            with db.read() as conn:
                conn.execute("SELECT 1 FROM ucis LIMIT 1").fetchone()
            out.append({"name": "Registry Service", "state": "Operational"})
        except Exception:
            out.append({"name": "Registry Service", "state": "Degraded"})
        ok = identifiers.detect_profile(identifiers.generate()) == identifiers.ACTIVE_PROFILE
        out.append({"name": "Matching Service", "state": "Operational" if ok else "Degraded"})
        rep = self.verify_audit()
        out.append({"name": "Audit & Signing", "state": "Operational" if rep["ok"] else "Attention",
                    "detail": {"events": rep["events"], "gaps": len(rep["sequence_gaps"]) + len(rep["mirror_missing"])}})
        out.append({"name": "API Gateway", "state": "Operational"})
        return out
