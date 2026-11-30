"""Conformance of the running service to docs/openapi.yaml (NFR-INT-01): route parity, request and response shapes, error shape."""
import json
import os
import re
import unittest

import yaml
from jsonschema import Draft202012Validator

from test_acceptance import ATT, Base, PUR  # noqa: E402
from sluci import identifiers
from sluci.client import Client, tokenise

SPEC = yaml.safe_load(open(os.path.join(os.path.dirname(__file__), "..", "docs", "openapi.yaml")))


def check(schema, value):
    doc = {"$ref": schema["$ref"], "components": SPEC["components"]} if "$ref" in schema else dict(schema, components=SPEC["components"])
    errs = sorted(Draft202012Validator(doc).iter_errors(value), key=lambda e: list(e.path))
    return ["%s: %s" % ("/".join(map(str, e.path)), e.message[:120]) for e in errs]


def body_schema(op, code="200"):
    return op["responses"][code]["content"]["application/json"]["schema"]


def norm(path):
    return re.sub(r"\{[^}]+\}|<[^>]+>", "{}", path)


class TestContractStructure(Base):
    def test_every_reference_resolves_and_operation_ids_are_unique(self):
        text = json.dumps(SPEC)
        refs = set(re.findall(r'"\$ref": "#/components/([a-zA-Z]+)/([A-Za-z]+)"', text))
        for kind, name in refs:
            self.assertIn(name, SPEC["components"][kind], "%s/%s" % (kind, name))
        ids = [op["operationId"] for p in SPEC["paths"].values() for m, op in p.items() if m in ("get", "post")]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(SPEC["openapi"], "3.1.0")

    def test_routes_and_spec_describe_the_same_operations(self):
        live = {(norm(r.rule), m.lower()) for r in self.app.url_map.iter_rules() if r.rule.startswith("/api/v1")
                for m in r.methods - {"HEAD", "OPTIONS"}}
        live.discard((norm("/api/v1/demo/credentials"), "get"))      # demo-only route, switched off by SLUCI_DEMO=0
        spec = {(norm(path), m) for path, ops in SPEC["paths"].items() for m in ops if m in ("get", "post")}
        self.assertEqual(live - spec, set(), "routes missing from the contract")
        self.assertEqual(spec - live, set(), "contract entries without a route")


class TestContractBehaviour(Base):
    def op_of(self, path, method):
        return SPEC["paths"][path][method]

    def assert_ok(self, schema, value):
        self.assertEqual(check(schema, value), [], json.dumps(value)[:300])

    def test_public_endpoints(self):
        h = self.tc.get("/api/v1/health").get_json()
        self.assert_ok(body_schema(self.op_of("/api/v1/health", "get")), h)
        k = self.tc.get("/api/v1/audit/public-key").get_json()
        self.assert_ok(body_schema(self.op_of("/api/v1/audit/public-key", "get")), k)

    def test_institution_endpoints_match_the_contract(self):
        moh, key = self.inst()
        msp, skey = self.inst("MSP-001")
        S = SPEC["components"]["schemas"]
        ref = lambda n: {"$ref": "#/components/schemas/" + n}
        req = {"purpose": PUR, "token": tokenise(key, "CF-1", PUR), "local_duplicate_check_completed": ATT}
        self.assert_ok(ref("AssignRequest"), req)
        code, a = moh.post("/api/v1/assign", req)
        self.assertEqual(code, 200)
        self.assert_ok(body_schema(self.op_of("/api/v1/assign", "post")), a)
        code, a2 = moh.post("/api/v1/assign", req)
        self.assert_ok(body_schema(self.op_of("/api/v1/assign", "post")), a2)
        for tok, expect in ((tokenise(key, "CF-1", PUR), "match"), (tokenise(key, "CF-unknown", PUR), "no_match_within_coverage")):
            code, m = moh.post("/api/v1/match", {"purpose": PUR, "token": tok})
            self.assert_ok(body_schema(self.op_of("/api/v1/match", "post")), m)
            self.assertEqual(m["outcome"], expect)
        lreq = {"purpose": "social_protection_matching", "token": tokenise(skey, "CF-S", "social_protection_matching"),
                "uci": a["uci"], "association_basis": "document_checked"}
        self.assert_ok(ref("LinkRequest"), lreq)
        code, l = msp.post("/api/v1/link", lreq)
        self.assertEqual(code, 200)
        self.assert_ok(body_schema(self.op_of("/api/v1/link", "post")), l)
        schema = body_schema(self.op_of("/api/v1/validate", "post"))
        for caller, uci, want in ((moh, a["uci"], "status"), (self.inst("MOE-001")[0], a["uci"], "outcome"),
                                  (moh, identifiers.generate(), "outcome"), (moh, "SL-UCI-0000", "reason")):
            code, v = caller.post("/api/v1/validate", {"purpose": "format_validation", "uci": uci})
            self.assertEqual(code, 200)
            self.assert_ok(schema, v)
            self.assertIn(want, v)
        creq = {"uci": a["uci"], "kind": "correction", "detail": "Conformance case"}
        self.assert_ok(ref("CaseOpenRequest"), creq)
        code, c = moh.post("/api/v1/cases", creq)
        self.assertEqual(code, 201)
        self.assert_ok(body_schema(self.op_of("/api/v1/cases", "post"), "201"), c)
        old, new = tokenise(key, "CF-1", PUR), tokenise("rotated-key-0123456789abcdef", "CF-1", PUR)
        rreq = {"purpose": PUR, "pairs": [{"old_token": old, "new_token": new}]}
        self.assert_ok(ref("RekeyRequest"), rreq)
        code, r = moh.post("/api/v1/rekey", rreq)
        self.assertEqual(code, 200)
        self.assert_ok(body_schema(self.op_of("/api/v1/rekey", "post")), r)
        code, n = moh.get("/api/v1/notifications")
        self.assert_ok(body_schema(self.op_of("/api/v1/notifications", "get")), n)

    def test_requests_the_contract_rejects_are_rejected_by_the_service(self):
        moh, key = self.inst()
        bad = [("/api/v1/assign", {"purpose": PUR, "token": "not-a-token"}), ("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "x", PUR), "name": "A"}),
               ("/api/v1/match", {"purpose": PUR}), ("/api/v1/link", {"purpose": PUR, "token": tokenise(key, "x", PUR), "uci": identifiers.generate()}),
               ("/api/v1/cases", {"uci": identifiers.generate(), "kind": "other", "detail": "x"})]
        ops = {"/api/v1/assign": "AssignRequest", "/api/v1/match": "MatchRequest", "/api/v1/link": "LinkRequest", "/api/v1/cases": "CaseOpenRequest"}
        for path, payload in bad:
            self.assertNotEqual(check({"$ref": "#/components/schemas/" + ops[path]}, payload), [], "contract accepts %s" % payload)
            code, body = moh.post(path, payload)
            self.assertGreaterEqual(code, 400)
            self.assertEqual(check({"$ref": "#/components/schemas/Error"}, body), [])

    def test_operator_and_oversight_endpoints_match_the_contract(self):
        op, ov = self.op(), self.ovs()
        for path, qs in (("/api/v1/admin/stats", ""), ("/api/v1/admin/requests", "?limit=5"), ("/api/v1/admin/cases", ""), ("/api/v1/admin/institutions", ""),
                         ("/api/v1/admin/purposes", ""), ("/api/v1/admin/system", ""), ("/api/v1/admin/audit", "?limit=5")):
            code, body = op.get(path + qs)
            self.assertEqual(code, 200, path)
            self.assert_ok(body_schema(self.op_of(path, "get")), body)
        for path, qs in (("/api/v1/oversight/audit", "?limit=5"), ("/api/v1/oversight/verify", "")):
            code, body = ov.get(path + qs)
            self.assertEqual(code, 200, path)
            self.assert_ok(body_schema(self.op_of(path, "get")), body)
        code, a = ov.post("/api/v1/oversight/anchor")
        self.assert_ok(body_schema(self.op_of("/api/v1/oversight/anchor", "post")), a)
        moh, key = self.inst()
        _, a = moh.post("/api/v1/assign", {"purpose": PUR, "token": tokenise(key, "CF-OP", PUR), "local_duplicate_check_completed": ATT})
        code, rec = op.get("/api/v1/admin/uci/" + a["uci"])
        self.assert_ok(body_schema(self.op_of("/api/v1/admin/uci/{uci}", "get")), rec)
        code, err = op.get("/api/v1/admin/linkages")
        self.assertEqual(code, 403)
        self.assert_ok(self.op_of("/api/v1/admin/linkages", "get")["responses"]["403"]["content"]["application/json"]["schema"] if "content" in self.op_of("/api/v1/admin/linkages", "get")["responses"]["403"] else SPEC["components"]["responses"]["Error"]["content"]["application/json"]["schema"], err)
        code, c = op.post("/api/v1/admin/cases", {"uci": a["uci"], "kind": "correction", "detail": "Operator case"})
        self.assertEqual(code, 201)
        o2 = self.creds["operator2"]
        code, r = Client(self.tc, o2["kid"], o2["secret"]).post("/api/v1/admin/cases/%d/resolve" % c["case_id"], {"action": "no_change", "note": "ok"})
        self.assertEqual(code, 200)
        self.assert_ok(SPEC["paths"]["/api/v1/admin/cases/{id}/resolve"]["post"]["responses"]["200"]["content"]["application/json"]["schema"], r)

    def test_unsigned_and_wrong_role_calls_use_the_error_shape(self):
        r = self.tc.post("/api/v1/match", json={"purpose": PUR, "token": "TK-" + "A" * 32})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(check({"$ref": "#/components/schemas/Error"}, r.get_json()), [])
        moh, _ = self.inst()
        code, body = moh.get("/api/v1/admin/stats")
        self.assertEqual(code, 403)
        self.assertEqual(check({"$ref": "#/components/schemas/Error"}, body), [])


if __name__ == "__main__":
    unittest.main()
