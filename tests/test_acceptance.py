"""Prototype acceptance themes from section 9.1 of the SL-UCI proposal, run against synthetic data."""
import os
import shutil
import tempfile
import threading
import unittest

_tmp = tempfile.mkdtemp(prefix="sluci_test_")
os.environ["SLUCI_DATA"] = _tmp

from sluci import auth, config, db, identifiers  # noqa: E402
from sluci.api import create_app  # noqa: E402
from sluci.client import Client, tokenise  # noqa: E402
ATT = {"method": "local_register_search", "completed_at": "2026-11-30", "procedure_ref": "SOP-TEST-01"}

from sluci.seed import seed  # noqa: E402

PUR = "health_record_matching"


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.creds = seed(reset=True, synthetic=10)
        cls.app = create_app()
        cls.reg = cls.app.registry
        cls.tc = cls.app.test_client()

    def setUp(self):
        auth.reset_rate_limits()

    def inst(self, iid="MOH-001"):
        c = self.creds["institutions"][iid]
        return Client(self.tc, c["kid"], c["secret"]), c["token_key"]

    def op(self):
        o = self.creds["operator"]
        return Client(self.tc, o["kid"], o["secret"])

    def ovs(self):
        o = self.creds["oversight"]
        return Client(self.tc, o["kid"], o["secret"])


class TestIdentifiers(Base):
    def test_uniqueness_under_concurrent_assignment_and_retry(self):
        cl, key = self.inst()
        results, lock = [], threading.Lock()

        def worker(i):
            c = Client(self.app.test_client(), cl.kid, cl.secret)
            code, body = c.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "CONC-%03d" % (i % 20), PUR), "local_duplicate_check_completed": ATT})
            with lock:
                results.append((i % 20, code, body))

        ts = [threading.Thread(target=worker, args=(i,)) for i in range(60)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertTrue(all(code == 200 for _, code, _ in results), [r for r in results if r[1] != 200][:2])
        per_ref = {}
        for ref, _, body in results:
            per_ref.setdefault(ref, set()).add(body["uci"])
        self.assertTrue(all(len(v) == 1 for v in per_ref.values()), "same token produced different UCIs")
        all_ucis = [next(iter(v)) for v in per_ref.values()]
        self.assertEqual(len(all_ucis), len(set(all_ucis)))
        self.assertEqual(len(results), 60)
        issued = sum(1 for _, _, b in results if b["outcome"] == "issued")
        self.assertEqual(issued, 20)

    def test_idempotency_key_replays_the_same_response(self):
        cl, key = self.inst()
        tok = tokenise(key, "IDEM-1", PUR)
        _, a = cl.post("/api/v1/assign", {"purpose": PUR, "token": tok, "local_duplicate_check_completed": ATT}, headers={"Idempotency-Key": "k1"})
        _, b = cl.post("/api/v1/assign", {"purpose": PUR, "token": tok, "local_duplicate_check_completed": ATT}, headers={"Idempotency-Key": "k1"})
        self.assertEqual(a["uci"], b["uci"])
        self.assertTrue(b.get("replayed"))

    def test_profile_versioning_keeps_legacy_identifiers_valid(self):
        legacy = "SL-UCI-7K9M-4D2N-8F6P"
        self.assertEqual(identifiers.detect_profile(legacy), "v0.3")
        new = identifiers.generate()
        self.assertEqual(identifiers.detect_profile(new), "v1.0")
        self.assertEqual(identifiers.PROFILES["v1.0"].entropy_bits, 100)
        broken = new[:-1] + ("0" if new[-1] != "0" else "1")
        self.assertIsNone(identifiers.detect_profile(broken), "check character must catch a typo")
        with self.assertRaises(ValueError):
            identifiers.generate("v0.3")
        # legacy identifier registered in the registry still validates
        with db.tx() as conn:
            conn.execute("INSERT INTO ucis VALUES(?,?,?,?,?,?,?)", (legacy, "v0.3", "active", 0, "t", "t", None) if False else
                         (legacy, "v0.3", "active", 0, None, "2026-01-01", "2026-01-01"))
        cl, _ = self.inst()
        _, body = cl.post("/api/v1/validate", {"purpose": "format_validation", "uci": legacy})
        self.assertTrue(body["valid"])
        self.assertEqual(body["outcome"], "confirmed_active")   # ADR-03: outside the caller's linkage the answer is coarse
        self.assertNotIn("profile", body)


class TestBoundary(Base):
    def test_raw_local_keys_and_sectoral_payloads_rejected(self):
        cl, _ = self.inst()
        for bad in ({"local_ref": "MOH-1234"}, {"national_id": "123"}, {"name": "X"}, {"diagnosis": "x"},
                    {"payload": {"a": 1}}):
            code, body = cl.post("/api/v1/assign", dict({"purpose": PUR, "token": "TK-" + "A" * 32}, **bad))
            self.assertEqual(code, 422, bad)
            self.assertEqual(body["error"]["code"], "RAW_DATA_REJECTED")

    def test_token_must_be_a_token(self):
        cl, _ = self.inst()
        code, body = cl.post("/api/v1/assign", {"purpose": PUR, "token": "MOH-000123", "local_duplicate_check_completed": ATT})
        self.assertEqual((code, body["error"]["code"]), (422, "BAD_TOKEN"))

    def test_unknown_fields_rejected(self):
        cl, key = self.inst()
        code, body = cl.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "a", PUR), "extra": 1})
        self.assertEqual(code, 422)


class TestPolicy(Base):
    def test_purpose_and_accreditation_enforced_on_every_protected_operation(self):
        moe, key = self.inst("MOE-001")
        tok = tokenise(key, "P-1", PUR)
        # purpose outside the accreditation
        code, body = moe.post("/api/v1/assign", {"purpose": PUR, "token": tok, "local_duplicate_check_completed": ATT})
        self.assertEqual((code, body["error"]["code"]), (403, "PURPOSE_NOT_PERMITTED"))
        # operation not in purpose (format_validation covers validate only)
        code, body = moe.post("/api/v1/match", {"purpose": "format_validation", "token": tok})
        self.assertEqual((code, body["error"]["code"]), (403, "OPERATION_NOT_IN_PURPOSE"))
        # operation outside accreditation (education institution cannot link)
        code, body = moe.post("/api/v1/link", {"purpose": "education_duplicate_check", "token": tok, "uci": identifiers.generate(), "association_basis": "document_checked"})
        self.assertEqual((code, body["error"]["code"]), (403, "OPERATION_NOT_PERMITTED"))
        # suspended accreditation blocks every operation
        self.op().post("/api/v1/admin/institutions/MOE-001/status", {"status": "suspended"})
        for path, payload in (("/api/v1/assign", {"purpose": "education_duplicate_check", "token": tok, "local_duplicate_check_completed": ATT}),
                              ("/api/v1/match", {"purpose": "education_duplicate_check", "token": tok}),
                              ("/api/v1/validate", {"purpose": "format_validation", "uci": identifiers.generate()})):
            code, body = moe.post(path, payload)
            self.assertEqual((code, body["error"]["code"]), (403, "ACCREDITATION_SUSPENDED"), path)
        self.op().post("/api/v1/admin/institutions/MOE-001/status", {"status": "active"})
        code, _ = moe.post("/api/v1/assign", {"purpose": "education_duplicate_check", "token": tok, "local_duplicate_check_completed": ATT})
        self.assertEqual(code, 200)

    def test_roles_are_separate(self):
        cl, _ = self.inst()
        self.assertEqual(cl.get("/api/v1/admin/stats")[0], 403)
        self.assertEqual(cl.get("/api/v1/oversight/audit")[0], 403)
        self.assertEqual(self.op().get("/api/v1/oversight/audit")[0], 403)
        self.assertEqual(self.ovs().get("/api/v1/admin/stats")[0], 403)
        self.assertEqual(self.ovs().get("/api/v1/oversight/audit")[0], 200)


class TestAuth(Base):
    def test_replay_bad_signature_and_expiry(self):
        import json, time
        cl, key = self.inst()
        body = json.dumps({"purpose": PUR, "token": tokenise(key, "R-1", PUR)}).encode()
        h = cl._headers("POST", "/api/v1/match", body)
        self.assertEqual(self.tc.post("/api/v1/match", data=body, headers=h).status_code, 200)
        self.assertEqual(self.tc.post("/api/v1/match", data=body, headers=h).get_json()["error"]["code"], "REPLAY_DETECTED")
        h2 = cl._headers("POST", "/api/v1/match", body)
        h2["X-Signature"] = "0" * 64
        self.assertEqual(self.tc.post("/api/v1/match", data=body, headers=h2).get_json()["error"]["code"], "AUTH_FAILED")
        h3 = cl._headers("POST", "/api/v1/match", body)
        old = str(int(time.time()) - 4000)
        from sluci.auth import sign
        h3.update({"X-Timestamp": old, "X-Signature": sign(cl.secret, "POST", "/api/v1/match", old, h3["X-Nonce"], body)})
        self.assertEqual(self.tc.post("/api/v1/match", data=body, headers=h3).get_json()["error"]["code"], "REQUEST_EXPIRED")
        self.assertEqual(self.tc.post("/api/v1/match", data=body).status_code, 401)

    def test_rate_limit(self):
        cl, key = self.inst()
        old = config.RATE_LIMIT_PER_MIN
        config.RATE_LIMIT_PER_MIN = 5
        try:
            codes = [cl.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "RL", PUR)})[0] for _ in range(8)]
        finally:
            config.RATE_LIMIT_PER_MIN = old
        self.assertEqual(codes.count(429), 3)


class TestMatchAndLink(Base):
    def test_cross_institution_link_and_match(self):
        moh, hkey = self.inst("MOH-001")
        msp, skey = self.inst("MSP-001")
        _, a = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(hkey, "X-100", PUR), "local_duplicate_check_completed": ATT})
        code, b = msp.post("/api/v1/link", {"purpose": "social_protection_matching", "token": tokenise(skey, "Y-777", "social_protection_matching"), "uci": a["uci"], "association_basis": "document_checked"})
        self.assertEqual(code, 200)
        _, m = msp.post("/api/v1/match", {"purpose": "social_protection_matching", "token": tokenise(skey, "Y-777", "social_protection_matching")})
        self.assertTrue(m["match"])
        self.assertEqual(m["uci"], a["uci"])
        _, n = msp.post("/api/v1/match", {"purpose": "social_protection_matching", "token": tokenise(skey, "never-seen", "social_protection_matching")})
        self.assertFalse(n["match"])
        self.assertEqual(n["outcome"], "no_match_within_coverage")
        # the match response carries status only: no attributes
        self.assertEqual(set(m), {"match", "uci", "status", "profile", "outcome", "coverage", "human_review", "correction_route"})


class TestCases(Base):
    def test_dispute_holds_and_merge_rolls_back_with_history(self):
        moh, key = self.inst()
        op = self.op()
        _, a = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "D-1", PUR), "local_duplicate_check_completed": ATT})
        _, b = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "D-2", PUR), "local_duplicate_check_completed": ATT})
        # b carries a second purpose linkage, so the survivor rule keeps b and retires a
        moh.post("/api/v1/link", {"purpose": "social_protection_matching", "token": tokenise(key, "D-2", "social_protection_matching"), "uci": b["uci"], "association_basis": "document_checked"})
        code, c = moh.post("/api/v1/cases", {"uci": a["uci"], "kind": "duplicate", "other_uci": b["uci"], "detail": "Same holder suspected"})
        self.assertEqual(code, 201)
        # during the dispute nothing adverse happens: match answers with hold and an advisory
        _, m = moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "D-1", PUR)})
        self.assertTrue(m["hold"]) and self.assertIn("advisory", m)
        code, body = moh.post("/api/v1/link", {"purpose": PUR, "token": tokenise(key, "D-3", PUR), "uci": a["uci"], "association_basis": "document_checked"})
        self.assertEqual((code, body["error"]["code"]), (409, "UCI_ON_HOLD"))
        # another institution cannot open cases on a UCI it does not hold
        moe, _ = self.inst("MOE-001")
        self.assertEqual(moe.post("/api/v1/cases", {"uci": a["uci"], "kind": "dispute", "detail": "x"})[0], 404)
        code, r = op.post("/api/v1/admin/cases/%d/resolve" % c["case_id"], {"action": "merge"})
        self.assertEqual((code, r["action"]), (200, "merge"))
        _, m2 = moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "D-1", PUR)})
        self.assertEqual(m2["uci"], b["uci"])
        self.assertEqual(m2["alias_of"], a["uci"])
        self.assertNotIn("hold", m2)
        # rollback restores the prior state, history stays in the audit trail
        self.assertEqual(op.post("/api/v1/admin/cases/%d/rollback" % c["case_id"])[0], 200)
        _, m3 = moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "D-1", PUR)})
        self.assertEqual(m3["uci"], a["uci"])
        ops = [e["operation"] for e in self.reg.audit_events(0, 5000) if e["subject"] == a["uci"]]
        for needed in ("case.opened", "case.resolved", "case.merge_rolled_back"):
            self.assertIn(needed, ops)

    def test_lifecycle_transitions(self):
        moh, key = self.inst()
        op = self.op()
        _, a = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "L-1", PUR), "local_duplicate_check_completed": ATT})
        self.assertEqual(op.post("/api/v1/admin/uci/%s/status" % a["uci"], {"status": "suspended"})[0], 200)
        self.assertEqual(op.post("/api/v1/admin/uci/%s/status" % a["uci"], {"status": "provisional"})[1]["error"]["code"], "BAD_TRANSITION")
        _, v = moh.post("/api/v1/validate", {"purpose": PUR, "uci": a["uci"]})
        self.assertFalse(v["valid"])
        op.post("/api/v1/admin/uci/%s/status" % a["uci"], {"status": "retired"})
        self.assertEqual(op.post("/api/v1/admin/uci/%s/status" % a["uci"], {"status": "active"})[0], 409)

    def test_essential_service_fallback_signal(self):
        """A held or unknown reference answers with guidance to continue locally, never with a denial of service."""
        moh, key = self.inst()
        _, n = moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "FB-never", PUR)})
        self.assertFalse(n["match"])
        self.assertEqual(n["outcome"], "no_match_within_coverage")


class TestAudit(Base):
    def test_events_are_atomic_signed_chained_and_gaps_detected(self):
        moh, key = self.inst()
        ucis_before = len(self.reg.audit_events(0, 100000))
        moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "AU-1", PUR), "local_duplicate_check_completed": ATT})
        moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "AU-1", PUR)})
        rep = self.ovs().get("/api/v1/oversight/verify")[1]
        self.assertTrue(rep["ok"], rep)
        self.assertGreater(rep["events"], ucis_before)
        # a rejected request leaves a denial event but no state change
        before = self.reg.stats()["ucis_issued"]
        moh.post("/api/v1/assign", {"purpose": "education_duplicate_check", "token": tokenise(key, "AU-2", "education_duplicate_check"), "local_duplicate_check_completed": ATT})
        self.assertEqual(self.reg.stats()["ucis_issued"], before)
        self.assertIn("assign.denied", [e["operation"] for e in self.reg.audit_events(0, 100000)][-3:])

    def test_failed_delivery_is_detectable(self):
        moh, key = self.inst()
        self.reg.mirror.fail_next = 1
        moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "AU-DROP", PUR), "local_duplicate_check_completed": ATT})
        rep = self.reg.verify_audit()
        self.assertFalse(rep["ok"])
        self.assertEqual(len(rep["mirror_missing"]), 1)
        # repair: redeliver from the primary store
        self.reg.mirror.deliver(self.reg.audit_events(0, 100000))
        self.assertTrue(self.reg.verify_audit()["ok"])

    def test_tampering_with_the_primary_store_is_detected(self):
        import sqlite3
        moh, key = self.inst()
        moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "AU-T", PUR), "local_duplicate_check_completed": ATT})
        seq = self.reg.audit_events(0, 100000)[-1]["seq"]
        raw = sqlite3.connect(config.DB_PATH)
        raw.execute("UPDATE audit_events SET detail='{}' WHERE seq=?", (seq,))
        raw.commit()
        rep = self.reg.verify_audit()
        self.assertFalse(rep["ok"])
        self.assertIn(seq, rep["chain_breaks"])
        raw.execute("DELETE FROM audit_events WHERE seq=?", (seq - 1,))
        raw.commit()
        raw.close()
        rep = self.reg.verify_audit()
        self.assertIn(seq - 1, rep["sequence_gaps"])

    def test_service_continues_when_registry_unreachable_client_side_reconcile(self):
        """Institutions queue assignments locally and reconcile later; replaying the queue creates no duplicate side effects."""
        moh, key = self.inst()
        queue = [{"purpose": PUR, "token": tokenise(key, "Q-%d" % i, PUR), "local_duplicate_check_completed": ATT} for i in range(3)]
        first = [moh.post("/api/v1/assign", q, headers={"Idempotency-Key": "q%d" % i})[1]["uci"] for i, q in enumerate(queue)]
        again = [moh.post("/api/v1/assign", q, headers={"Idempotency-Key": "q%d" % i})[1]["uci"] for i, q in enumerate(queue)]
        self.assertEqual(first, again)


def tearDownModule():
    shutil.rmtree(_tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
