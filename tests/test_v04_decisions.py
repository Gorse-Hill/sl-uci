"""v0.4 tests: one or more per backlog item P-01 to P-08, each tied to the decision it implements."""
import json
import unittest

from test_acceptance import ATT, Base, PUR  # noqa: E402  (importing sets the temp data directory)
from sluci import identifiers
from sluci.client import tokenise, purpose_key
from sluci.service import Registry


class TestP01CheckSymbol(unittest.TestCase):
    def test_every_single_substitution_and_adjacent_swap_is_caught(self):
        u = identifiers.generate()
        body = u[len("SL-UCI-"):].replace("-", "")
        missed = 0
        for pos in range(20):
            for ch in identifiers.ALPHABET:
                if ch == body[pos]:
                    continue
                t = body[:pos] + ch + body[pos + 1:]
                cand = "SL-UCI-" + "-".join(t[i:i + 4] for i in range(0, 20, 4)) + "-" + body[20:]
                if identifiers.detect_profile(cand) == "v1.0":
                    missed += 1
        self.assertEqual(missed, 0)
        swaps = 0
        for pos in range(19):
            if body[pos] != body[pos + 1]:
                t = body[:pos] + body[pos + 1] + body[pos] + body[pos + 2:20]
                cand = "SL-UCI-" + "-".join(t[i:i + 4] for i in range(0, 20, 4)) + "-" + body[20:]
                swaps += identifiers.detect_profile(cand) == "v1.0"
        self.assertEqual(swaps, 0)

    def test_check_symbol_uses_the_37_symbol_alphabet_and_old_check_stays_valid(self):
        seen = {identifiers.generate()[-1] for _ in range(1500)}
        self.assertTrue(seen & set("*~$=U"), "extra check symbols appear in issued references")
        self.assertEqual(len(identifiers.CHECK_ALPHABET), 37)
        old = identifiers.PROFILES["v1.0-chk32"]
        self.assertFalse(old.issuing)
        self.assertEqual(identifiers.detect_profile(old.generate()), "v1.0-chk32")


class TestP02LocalDuplicateCheck(Base):
    def test_new_issue_records_the_attestation_and_missing_one_is_refused(self):
        cl, key = self.inst()
        code, b = cl.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "P02-A", PUR)})
        self.assertEqual((code, b["error"]["code"]), (422, "LOCAL_DUPLICATE_CHECK_MISSING"))
        code, b = cl.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "P02-A", PUR),
                                             "local_duplicate_check_completed": {"method": "guess", "completed_at": "2026-11-30", "procedure_ref": "x"}})
        self.assertEqual((code, b["error"]["code"]), (422, "BAD_DUPLICATE_CHECK"))
        code, b = cl.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "P02-A", PUR), "local_duplicate_check_completed": ATT})
        self.assertEqual((code, b["outcome"]), (200, "issued"))
        ev = [e for e in self.reg.audit_events(0, 5000) if e["operation"] == "assign.issued" and e["subject"] == b["uci"]]
        self.assertTrue(ev)
        self.assertIn("SOP-TEST-01", json.dumps(ev[-1]))
        # a repeat of the same token needs no new attestation
        code, b2 = cl.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "P02-A", PUR)})
        self.assertEqual((code, b2["outcome"]), (200, "existing"))


class TestP03CoarseValidation(Base):
    def test_unknown_retired_and_suspended_look_alike_outside_the_callers_linkage(self):
        moh, key = self.inst()
        op = self.op()
        moe, _ = self.inst("MOE-001")
        _, a = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "P03-A", PUR), "local_duplicate_check_completed": ATT})
        _, b = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "P03-B", PUR), "local_duplicate_check_completed": ATT})
        op.post("/api/v1/admin/uci/%s/status" % b["uci"], {"status": "suspended", "reason": "test"})
        unknown = identifiers.generate()
        v = lambda u: moe.post("/api/v1/validate", {"purpose": "format_validation", "uci": u})[1]
        active, susp, unk = v(a["uci"]), v(b["uci"]), v(unknown)
        self.assertEqual(set(active), {"valid", "outcome"})
        self.assertEqual(susp, unk)                      # same shape and value for suspended and unknown
        self.assertEqual(susp["outcome"], "not_confirmed")
        # inside its own linkage the holder sees the detail
        own = moh.post("/api/v1/validate", {"purpose": PUR, "uci": a["uci"]})[1]
        self.assertEqual(own["status"], "active")
        # syntax failure stays distinguishable, it carries no registry information
        self.assertEqual(v("SL-UCI-0000")["reason"], "syntax")


class TestP04PerPurposeKeys(unittest.TestCase):
    def test_same_record_gives_unrelated_tokens_per_purpose(self):
        k = "a" * 32
        t1 = tokenise(k, "REC-1", "health_record_matching")
        t2 = tokenise(k, "REC-1", "social_protection_matching")
        self.assertNotEqual(t1, t2)
        self.assertEqual(t1, tokenise(k, "REC-1", "health_record_matching"))
        self.assertNotEqual(purpose_key(k, "a"), purpose_key(k, "b"))


class TestP04Service(Base):
    def test_token_for_other_purpose_does_not_match(self):
        moh, key = self.inst()
        moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "P04-1", PUR), "local_duplicate_check_completed": ATT})
        _, m = moh.post("/api/v1/match", {"purpose": "social_protection_matching", "token": tokenise(key, "P04-1", "social_protection_matching")})
        self.assertFalse(m["match"])
        _, m = moh.post("/api/v1/match", {"purpose": "social_protection_matching", "token": tokenise(key, "P04-1", PUR)})
        self.assertFalse(m["match"])


class TestP05PurposeCatalogue(Base):
    def test_structured_legal_reference_and_effective_window(self):
        from sluci import db
        with db.read() as conn:
            r = conn.execute("SELECT * FROM purposes WHERE code=?", (PUR,)).fetchone()
        self.assertTrue(r["legal_instrument"] and r["legal_provision"] and r["effective_from"])
        cl, key = self.inst()
        with db.tx() as conn:
            conn.execute("UPDATE purposes SET effective_to='2026-01-02' WHERE code='education_duplicate_check'")
        moe, ek = self.inst("MOE-001")
        code, b = moe.post("/api/v1/match", {"purpose": "education_duplicate_check", "token": tokenise(ek, "P05", "education_duplicate_check")})
        self.assertEqual((code, b["error"]["code"]), (403, "PURPOSE_NOT_EFFECTIVE"))
        with db.tx() as conn:
            conn.execute("UPDATE purposes SET effective_to=NULL WHERE code='education_duplicate_check'")
        self.assertEqual(moe.post("/api/v1/match", {"purpose": "education_duplicate_check", "token": tokenise(ek, "P05", "education_duplicate_check")})[0], 200)

    def test_retention_schedule_carries_a_class_field(self):
        from sluci import db
        with db.read() as conn:
            rows = conn.execute("SELECT record_class, disposal FROM retention_schedule").fetchall()
        self.assertGreaterEqual(len(rows), 5)
        self.assertIn("audit_event", [r["record_class"] for r in rows])


class TestP06MergeRules(Base):
    def _pair(self, tag):
        moh, key = self.inst()
        _, a = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, tag + "-A", PUR), "local_duplicate_check_completed": ATT})
        _, b = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, tag + "-B", PUR), "local_duplicate_check_completed": ATT})
        return moh, key, a["uci"], b["uci"]

    def _case(self, moh, a, b):
        return moh.post("/api/v1/cases", {"uci": a, "kind": "duplicate", "other_uci": b, "detail": "same holder suspected"})[1]["case_id"]

    def test_survivor_has_more_linkages_and_override_needs_a_reason(self):
        moh, key, a, b = self._pair("P06-1")
        moh.post("/api/v1/link", {"purpose": "social_protection_matching", "token": tokenise(key, "P06-1-B", "social_protection_matching"), "uci": b, "association_basis": "document_checked"})
        cid = self._case(moh, a, b)
        op = self.op()
        code, r = op.post("/api/v1/admin/cases/%d/resolve" % cid, {"action": "merge", "survivor": a})
        self.assertEqual((code, r["error"]["code"]), (422, "OVERRIDE_REASON_MISSING"))
        code, r = op.post("/api/v1/admin/cases/%d/resolve" % cid, {"action": "merge"})
        self.assertEqual(code, 200)
        _, m = moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "P06-1-A", PUR)})
        self.assertEqual((m["uci"], m["alias_of"]), (b, a))

    def test_tie_goes_to_the_earlier_issue_and_an_override_reverses_it(self):
        moh, key, a, b = self._pair("P06-2")
        with __import__("sluci.db", fromlist=["tx"]).tx() as conn:
            conn.execute("UPDATE ucis SET created='2025-01-01T00:00:00Z' WHERE uci=?", (b,))
        cid = self._case(moh, a, b)
        op = self.op()
        body = {"action": "merge", "survivor": a, "override_reason": "Reviewed paper record, a is the correct reference"}
        code, r = op.post("/api/v1/admin/cases/%d/resolve" % cid, body)
        self.assertEqual(r["status"], "awaiting_second_review")      # an override is treated as higher risk
        o2 = self.creds["operator2"]
        from sluci.client import Client
        code, r = Client(self.tc, o2["kid"], o2["secret"]).post("/api/v1/admin/cases/%d/resolve" % cid, body)
        self.assertEqual(code, 200)
        _, m = moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "P06-2-B", PUR)})
        self.assertEqual((m["uci"], m["alias_of"]), (a, b))

    def test_higher_risk_merge_needs_a_second_reviewer(self):
        moh, key, a, b = self._pair("P06-3")
        # a is known to two institutions, so retiring it is a higher-risk merge; b has more purposes so it survives
        msp, mkey = self.inst("MSP-001")
        moh.post("/api/v1/link", {"purpose": "social_protection_matching", "token": tokenise(key, "P06-3-A2", "social_protection_matching"), "uci": a, "association_basis": "document_checked"})
        msp.post("/api/v1/link", {"purpose": "social_protection_matching", "token": tokenise(mkey, "P06-3-X", "social_protection_matching"), "uci": a, "association_basis": "document_checked"})
        for tag in ("h",):
            moh.post("/api/v1/link", {"purpose": "health_record_matching", "token": tokenise(key, "P06-3-A3", "health_record_matching"), "uci": b, "association_basis": "document_checked"})
        moh.post("/api/v1/link", {"purpose": "education_duplicate_check", "token": tokenise(key, "x", "education_duplicate_check"), "uci": b, "association_basis": "document_checked"})
        cid = self._case(moh, a, b)
        op = self.op()
        code, r = op.post("/api/v1/admin/cases/%d/resolve" % cid, {"action": "merge", "survivor": b, "override_reason": "same outcome as rule"})
        self.assertEqual(r.get("status"), "awaiting_second_review", r)
        # the same reviewer cannot approve twice
        code, r = op.post("/api/v1/admin/cases/%d/resolve" % cid, {"action": "merge", "survivor": b, "override_reason": "same outcome as rule"})
        self.assertEqual(r.get("status"), "awaiting_second_review")
        o2 = self.creds["operator2"]
        from sluci.client import Client
        code, r = Client(self.tc, o2["kid"], o2["secret"]).post("/api/v1/admin/cases/%d/resolve" % cid, {"action": "merge", "survivor": b, "override_reason": "same outcome as rule"})
        self.assertEqual((code, r.get("action")), (200, "merge"))


class TestP07P08MatchResponses(Base):
    def test_outcome_categories_coverage_review_flag_and_correction_route(self):
        moh, key = self.inst()
        moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "P07-1", PUR), "local_duplicate_check_completed": ATT})
        _, hit = moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "P07-1", PUR)})
        self.assertEqual(hit["outcome"], "match")
        self.assertTrue(hit["human_review"])
        self.assertIn("Correction", hit["correction_route"])
        self.assertTrue(hit["coverage"])
        _, miss = moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "P07-never", PUR)})
        self.assertEqual(miss["outcome"], "no_match_within_coverage")
        self.assertTrue(miss["coverage"])

    def test_held_reference_reports_unable_to_determine(self):
        moh, key = self.inst()
        _, a = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "P07-2", PUR), "local_duplicate_check_completed": ATT})
        moh.post("/api/v1/cases", {"uci": a["uci"], "kind": "dispute", "detail": "holder disputes a link"})
        _, m = moh.post("/api/v1/match", {"purpose": PUR, "token": tokenise(key, "P07-2", PUR)})
        self.assertEqual(m["outcome"], "unable_to_determine")
        self.assertTrue(m["hold"])


class TestDemoSwitch(Base):
    def test_demo_credentials_route_closes_when_demo_mode_is_off(self):
        from sluci import config
        self.assertEqual(self.tc.get("/api/v1/demo/credentials").status_code, 200)
        config.DEMO_MODE = False
        try:
            self.assertEqual(self.tc.get("/api/v1/demo/credentials").status_code, 404)
        finally:
            config.DEMO_MODE = True


if __name__ == "__main__":
    unittest.main()


class TestIntakeEvidence(Base):
    def test_assign_reports_intake_level_without_names(self):
        cl, key = self.inst()
        code, b = cl.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "IN-1", PUR), "local_duplicate_check_completed": ATT,
                                             "intake_evidence": {"name_part_count": 1, "birth_year_present": False}})
        self.assertEqual((code, b["intake"]["level"]), (200, "sparse"))
        self.assertEqual(b["intake"]["collect"], ["third_name_part", "birth_year"])
        code, b = cl.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "IN-2", PUR), "local_duplicate_check_completed": ATT,
                                             "intake_evidence": {"name_part_count": 3, "birth_year_present": True}})
        self.assertEqual(b["intake"]["level"], "complete")
        code, b = cl.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "IN-3", PUR), "local_duplicate_check_completed": ATT,
                                             "intake_evidence": {"name_part_count": 2, "birth_year_present": True, "name": "x"}})
        self.assertEqual((code, b["error"]["code"]), (422, "BAD_INTAKE_EVIDENCE"))

    def test_levels(self):
        from sluci.service import intake_sufficiency as f
        self.assertEqual(f(3, True), {"level": "complete", "collect": []})
        self.assertEqual(f(3, False), {"level": "adequate", "collect": ["birth_year"]})
        self.assertEqual(f(2, True), {"level": "adequate", "collect": ["third_name_part"]})
        self.assertEqual(f(1, False), {"level": "sparse", "collect": ["third_name_part", "birth_year"]})
