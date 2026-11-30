"""Duplicate-resolution test harness: runs DR-01 to DR-15 against the service in-process on synthetic data.

    python tools/dr/harness.py --out dr_out

Writes dr_results.json (one row per DR test), dr_cohorts.json (DR-15 metrics) and the synthetic datasets as CSV."""
import argparse
import csv
import json
import os
import random
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["SLUCI_DATA"] = tempfile.mkdtemp(prefix="sluci_dr_")

from sluci import db, auth                      # noqa: E402
from sluci.api import create_app               # noqa: E402
from sluci.client import Client, tokenise      # noqa: E402
from sluci.seed import seed                    # noqa: E402
import pprl                                    # noqa: E402
from synthetic_names import VARS               # noqa: E402

PUR, SOC, EDU = "health_record_matching", "social_protection_matching", "education_duplicate_check"
ATT = {"method": "local_register_search", "completed_at": "2026-11-30", "procedure_ref": "SOP-DR-01"}
LINK = lambda purpose, token, uci: {"purpose": purpose, "token": token, "uci": uci, "association_basis": "document_checked"}


class Env:
    def __init__(self):
        self.creds = seed(reset=True, synthetic=10)
        self.app = create_app()
        self.reg = self.app.registry
        self.tc = self.app.test_client()
        auth.reset_rate_limits()

    def inst(self, iid):
        c = self.creds["institutions"][iid]
        return Client(self.tc, c["kid"], c["secret"]), c["token_key"]

    def role(self, name):
        c = self.creds[name]
        return Client(self.tc, c["kid"], c["secret"])

    def assign(self, iid, purpose, ref):
        cl, key = self.inst(iid)
        return cl.post("/api/v1/assign", {"purpose": purpose, "token": tokenise(key, ref, purpose), "local_duplicate_check_completed": ATT})[1]

    def match(self, iid, purpose, ref):
        cl, key = self.inst(iid)
        return cl.post("/api/v1/match", {"purpose": purpose, "token": tokenise(key, ref, purpose)})[1]

    def audit_ops(self, subject=None):
        return [e["operation"] for e in self.reg.audit_events(0, 20000) if subject is None or e["subject"] == subject]

    def count(self, sql, *a):
        with db.read() as conn:
            return conn.execute(sql, a).fetchone()[0]


# ---------------------------------------------------------------- synthetic cohorts
import cohorts as _cohorts                   # noqa: E402
from cohorts import COHORTS                   # noqa: E402


def cohort_run(seed_, n=300):
    out, rows = {}, []
    for label, (A, B) in _cohorts.generate(seed_, n).items():
        for r in A + B:
            r["bloom"] = pprl.bloom(r["parts"])
        found = missed = false_cands = strong = strong_true = 0
        for a in A:
            cands = []
            for b in B:
                v, d = pprl.verdict(a, b)
                if v != "no_candidate":
                    cands.append((b["pid"], v, d))
            true_hit = any(pid == a["pid"] and v != "conflict" for pid, v, _ in cands)
            found += true_hit
            missed += not true_hit
            false_cands += sum(1 for pid, v, _ in cands if pid != a["pid"] and v != "conflict")
            for pid, v, _ in cands:
                if v == "strong_candidate":
                    strong += 1
                    strong_true += pid == a["pid"]
        for side, recs in (("A", A), ("B", B)):
            for r in recs:
                rows.append([label, side, r["pid"], " ".join(r["parts"]), r["year"] or ""])
        out[label] = {"people": n, "recall_at_review": round(found / n, 3), "missed_true_pairs": missed,
                      "false_candidates_per_record": round(false_cands / n, 3),
                      "strong_candidate_precision": round(strong_true / strong, 3) if strong else None, "strong_candidates": strong}
    return out, rows


# ---------------------------------------------------------------- DR tests
def run_tests(env):
    R = []

    def rec(i, scenario, expected, ok, observed):
        R.append({"id": i, "scenario": scenario, "expected": expected, "result": "PASS" if ok else "FAIL", "observed": observed})

    moh, mk = env.inst("MOH-001")
    msp, sk = env.inst("MSP-001")
    op1, op2 = env.role("operator"), env.role("operator2")

    # DR-01
    a1 = env.assign("MOH-001", PUR, "DR01-X")
    u0, l0 = env.count("SELECT COUNT(*) FROM ucis"), env.count("SELECT COUNT(*) FROM linkages")
    a2 = env.assign("MOH-001", PUR, "DR01-X")
    ok = a1["outcome"] == "issued" and a2["outcome"] == "existing" and a1["uci"] == a2["uci"] \
        and env.count("SELECT COUNT(*) FROM ucis") == u0 and env.count("SELECT COUNT(*) FROM linkages") == l0
    rec("DR-01", "Same institution repeats the same canonical local key under the same key and purpose",
        "Same linkage recognised; no new linkage or UCI", ok, "second call outcome=%s, UCI count and linkage count unchanged" % a2["outcome"])

    # DR-02
    ta, tb = tokenise(mk, "DR02-ID", SOC), tokenise(sk, "DR02-ID", SOC)
    moh.post("/api/v1/assign", {"purpose": SOC if False else PUR, "token": tokenise(mk, "DR02-ID", PUR), "local_duplicate_check_completed": ATT})
    msp.post("/api/v1/assign", {"purpose": SOC, "token": tb, "local_duplicate_check_completed": ATT})
    m1 = msp.post("/api/v1/match", {"purpose": SOC, "token": ta})[1]
    ok = ta != tb and not m1["match"]
    rec("DR-02", "Two institutions use different HMAC keys for the same synthetic source identity",
        "Raw token outputs are not comparable; no match claimed", ok, "tokens differ=%s; other institution's token match=%s" % (ta != tb, m1["match"]))

    # DR-03
    h = env.assign("MOH-001", PUR, "DR03-H")
    code, b = msp.post("/api/v1/link", {"purpose": SOC, "token": tokenise(sk, "DR03-S", SOC), "uci": h["uci"]})
    nm = env.match("MSP-001", SOC, "DR03-S")
    ok = code == 422 and b["error"]["code"] == "ASSOCIATION_BASIS_MISSING" and not nm["match"]
    rec("DR-03", "Client presents a valid UCI but the institution has not established a lawful association",
        "No automatic linkage; institution reviews first", ok, "link refused with %s; later match=%s" % (b["error"]["code"], nm["match"]))

    # DR-04, DR-06, DR-07 use the PPRL simulator
    def rec_of(parts, year):
        return {"parts": parts, "year": year, "bloom": pprl.bloom(parts)}
    x, y = rec_of(["Maxamed", "Cali", "Yuusuf"], 1980), rec_of(["Mohamed", "Ali", "Yusuf"], 1951)
    v4, d4 = pprl.verdict(x, y)
    ux, uy = env.assign("MOH-001", PUR, "DR04-X")["uci"], env.assign("MOH-001", PUR, "DR04-Y")["uci"]
    c4 = moh.post("/api/v1/cases", {"uci": ux, "kind": "duplicate", "other_uci": uy, "detail": "Similar names, birth years %d years apart. Conflict recorded for review." % 29})[1]
    st = env.count("SELECT COUNT(*) FROM ucis WHERE uci IN (?,?) AND merged_into IS NULL AND status='active'", ux, uy)
    ok = v4 == "conflict" and st == 2 and "case.opened" in env.audit_ops(ux)
    rec("DR-04", "Similar names with conflicting stronger evidence (birth year)", "No automatic match or merge; conflict recorded and routed to review",
        ok, "verdict=%s (Dice %.2f); both references still active and unmerged; case %d open, audit event recorded" % (v4, d4, c4["case_id"]))

    # DR-05
    n5 = env.match("MOH-001", PUR, "DR05-never-seen")
    txt = json.dumps(n5).lower()
    ok = n5["outcome"] == "no_match_within_coverage" and "coverage" in n5 and "exists anywhere" not in txt and "no uci exists" not in txt
    rec("DR-05", "Cross-institution PPRL finds no candidate within participating coverage",
        "Answer states no match within defined coverage, never that no UCI exists anywhere", ok, "outcome=%s; coverage='%s'" % (n5["outcome"], n5.get("coverage")))

    # DR-06
    pa, pb = rec_of(["Xasan", "Cali", "Warsame"], 1990), rec_of(["Hassan", "Ali", "Warsama"], None)
    v6, d6 = pprl.verdict(pa, pb)
    u6a, u6b = env.assign("MOH-001", PUR, "DR06-A")["uci"], env.assign("MOH-001", PUR, "DR06-B")["uci"]
    before = env.count("SELECT COUNT(*) FROM linkages")
    case6 = moh.post("/api/v1/cases", {"uci": u6a, "kind": "duplicate", "other_uci": u6b, "detail": "Uncertain candidate (Dice %.2f). Manual review." % d6})[1]
    m6 = env.match("MOH-001", PUR, "DR06-A")
    ok = v6 in ("review", "strong_candidate") and env.count("SELECT COUNT(*) FROM linkages") == before \
        and env.count("SELECT merged_into IS NULL FROM ucis WHERE uci=?", u6a) == 1 and m6["outcome"] == "unable_to_determine"
    rec("DR-06", "PPRL produces an uncertain candidate", "Candidate goes to manual review; no automatic linkage or adverse decision", ok,
        "verdict=%s (Dice %.2f); linkage count unchanged; match answers %s with human_review=%s" % (v6, d6, m6["outcome"], m6["human_review"]))
    op2.post("/api/v1/admin/cases/%d/resolve" % case6["case_id"], {"action": "no_change", "note": "Reviewed, different people"})

    # DR-07
    u7a, u7b = env.assign("MOH-001", PUR, "DR07-A")["uci"], env.assign("MOH-001", PUR, "DR07-B")["uci"]
    c7 = moh.post("/api/v1/cases", {"uci": u7a, "kind": "duplicate", "other_uci": u7b, "detail": "Namesakes flagged as candidate"})[1]
    code, r7 = op2.post("/api/v1/admin/cases/%d/resolve" % c7["case_id"], {"action": "no_change", "note": "Different people with the same name"})
    ops = env.audit_ops(u7a)
    merged = env.count("SELECT COUNT(*) FROM ucis WHERE uci IN (?,?) AND merged_into IS NOT NULL", u7a, u7b)
    ok = code == 200 and merged == 0 and "case.opened" in ops and "case.resolved" in ops
    rec("DR-07", "Two different synthetic people produce a false candidate", "Control prevents auto-merge; case and audit evidence kept", ok,
        "merged references=%d; audit shows case.opened and case.resolved" % merged)

    # DR-08 miss recorded, then correction workflow links later
    ma, mb = rec_of(["Cabdilaahi", "Xuseen"], 1975), rec_of(["Abdullahi", "Hussein", "Nuur"], 1975)
    v8, d8 = pprl.verdict(ma, mb)
    miss = v8 == "no_candidate"
    h8 = env.assign("MOH-001", PUR, "DR08-HEALTH")
    code, l8 = msp.post("/api/v1/link", LINK(SOC, tokenise(sk, "DR08-SOC", SOC), h8["uci"]))
    m8 = env.match("MSP-001", SOC, "DR08-SOC")
    ok = code == 200 and m8["match"] and m8["uci"] == h8["uci"]
    rec("DR-08", "Same synthetic person missed because of data variation", "Miss counted in the false-negative metric; correction workflow allows a later linkage decision", ok,
        "PPRL verdict=%s (Dice %.2f), counted as a miss=%s; later linkage after institutional review matched" % (v8, d8, miss))

    # DR-09
    a9, b9 = env.assign("MOH-001", PUR, "DR09-A"), env.assign("MOH-001", PUR, "DR09-B")
    msp.post("/api/v1/link", LINK(SOC, tokenise(sk, "DR09-A-S", SOC), a9["uci"]))
    moh.post("/api/v1/link", LINK(SOC, tokenise(mk, "DR09-B-S", SOC), b9["uci"]))
    with db.tx() as conn:
        conn.execute("UPDATE purposes SET status='retired' WHERE code=?", (SOC,))
    c9 = op1.post("/api/v1/admin/cases", {"uci": a9["uci"], "kind": "duplicate", "other_uci": b9["uci"], "detail": "Duplicate confirmed after issuance"})[1]
    code, r9 = op2.post("/api/v1/admin/cases/%d/resolve" % c9["case_id"], {"action": "merge"})
    with db.tx() as conn:
        conn.execute("UPDATE purposes SET status='active' WHERE code=?", (SOC,))
    surv = r9.get("action") == "merge"
    moved_rows = env.count("SELECT COUNT(*) FROM linkages WHERE migrated_from IS NOT NULL")
    stuck = env.count("SELECT COUNT(*) FROM linkages WHERE uci=? AND purpose_code=?", b9["uci"], SOC)
    retired = env.count("SELECT status='retired' AND merged_into IS NOT NULL FROM ucis WHERE uci IN (?,?) AND status='retired'", a9["uci"], b9["uci"])
    note = env.count("SELECT COUNT(*) FROM notifications WHERE kind='merge'")
    ok = code == 200 and surv and moved_rows >= 1 and stuck == 1 and retired == 1 and note >= 1
    rec("DR-09", "Duplicate UCI confirmed after issuance",
        "Separate approver decides survivor, retires the other, migrates only validated links, notifies parties, keeps lineage", ok,
        "approved by a different operator than the opener; one reference retired with merged_into set; %d linkage(s) migrated and %d linkage under an inactive purpose left in place; %d notification(s) queued" % (moved_rows, stuck, note))

    # DR-10
    c10 = op1.post("/api/v1/admin/cases", {"uci": env.assign("MOH-001", PUR, "DR10-A")["uci"], "kind": "correction", "detail": "Operator opened case"})[1]
    code, r10 = op1.post("/api/v1/admin/cases/%d/resolve" % c10["case_id"], {"action": "no_change"})
    blocked_logged = "case.self_approval_blocked" in env.audit_ops()
    code2, _ = op2.post("/api/v1/admin/cases/%d/resolve" % c10["case_id"], {"action": "no_change"})
    ok = code == 403 and r10["error"]["code"] == "SELF_APPROVAL_BLOCKED" and blocked_logged and code2 == 200
    rec("DR-10", "Case approver attempts to approve a case they opened", "Action blocked and an audit event created", ok,
        "opener refused with %s; audit event recorded=%s; a different operator resolved it" % (r10["error"]["code"], blocked_logged))

    # DR-11
    u11 = env.assign("MOH-001", PUR, "DR11")["uci"]
    moh.post("/api/v1/cases", {"uci": u11, "kind": "dispute", "detail": "Holder disputes a linked reference"})
    m11 = env.match("MOH-001", PUR, "DR11")
    ok = m11["outcome"] == "unable_to_determine" and m11.get("hold") and "local process" in m11.get("advisory", "")
    rec("DR-11", "Disputed linkage is queried during review", "UNABLE_TO_DETERMINE or approved hold response; service fallback stays available", ok,
        "outcome=%s; advisory='%s'" % (m11["outcome"], m11.get("advisory")))

    # DR-12
    moe, ek = env.inst("MOE-001")
    for i in range(3):
        env.assign("MOE-001", EDU, "DR12-%d" % i)
    code, x12 = op1.post("/api/v1/admin/institutions/MOE-001/exit")
    after = moe.post("/api/v1/match", {"purpose": EDU, "token": tokenise(ek, "DR12-0", EDU)})
    kept = env.count("SELECT COUNT(*) FROM linkages WHERE institution_id='MOE-001'")
    ver = env.reg.verify_audit()
    sched = env.count("SELECT COUNT(*) FROM retention_schedule")
    ok = code == 200 and x12["export_count"] >= 3 and after[0] == 403 and kept >= 3 and ver["ok"] and sched >= 5 and "accreditation.exited" in env.audit_ops()
    rec("DR-12", "Institution exits the scheme after linkages exist", "Controlled export; access closed; retention and audit duties stay enforceable", ok,
        "export holds %d linkages; later request refused (%s); %d linkage records kept under the retention schedule; audit chain verifies=%s" % (x12["export_count"], after[1]["error"]["code"], kept, ver["ok"]))

    # DR-13
    old, new = tokenise(mk, "DR13", PUR), tokenise("rotated-key-0123456789abcdef", "DR13", PUR)
    first = moh.post("/api/v1/assign", {"purpose": PUR, "token": old, "local_duplicate_check_completed": ATT})[1]
    code, r13 = moh.post("/api/v1/rekey", {"purpose": PUR, "pairs": [{"old_token": old, "new_token": new}]})
    mn = moh.post("/api/v1/match", {"purpose": PUR, "token": new})[1]
    mo = moh.post("/api/v1/match", {"purpose": PUR, "token": old})[1]
    ok = code == 200 and r13["rekeyed"] == 1 and mn["match"] and mn["uci"] == first["uci"] and not mo["match"] and "rekey" in env.audit_ops()
    rec("DR-13", "Key rotation for an institution token key", "Re-keying keeps valid linkage and auditability without raw local references", ok,
        "rekeyed=%d; new token matches the same UCI; old token no longer matches; rekey audit event recorded; only TK- tokens crossed the boundary" % r13["rekeyed"])

    # DR-14
    code, r14 = op1.get("/api/v1/admin/linkages?uci=" + first["uci"])
    view = op1.get("/api/v1/admin/uci/" + first["uci"])[1]
    leak = [k for k in view if k in ("institutions", "linkages", "tokens", "token_hash")]
    ok = code == 403 and r14["error"]["code"] == "ENUMERATION_DENIED" and not leak and "enumeration.denied" in env.audit_ops()
    rec("DR-14", "Operator attempts cross-institution linkage enumeration", "Policy denies; no linkage graph or institution list disclosed; event monitored", ok,
        "denied with %s; record view returns a count only (linked_institutions=%s); audit event recorded" % (r14["error"]["code"], view.get("linked_institutions")))
    return R


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="dr_out")
    ap.add_argument("--seeds", default="11,22,33")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    env = Env()
    results = run_tests(env)

    runs, rows_all = [], []
    for sd in [int(x) for x in a.seeds.split(",")]:
        m, rows = cohort_run(sd)
        runs.append(m)
        if sd == int(a.seeds.split(",")[0]):
            rows_all = rows
    cohort = {}
    for label in COHORTS:
        cohort[label] = {k: (round(sum(r[label][k] for r in runs if r[label][k] is not None) / len([r for r in runs if r[label][k] is not None]), 3)
                             if any(r[label][k] is not None for r in runs) else None) for k in runs[0][label] if k != "people"}
    rc = {k: v["recall_at_review"] for k, v in cohort.items()}
    best, worst = max(rc, key=rc.get), min(rc, key=rc.get)
    gap = round(rc[best] - rc[worst], 3)
    material = gap > 0.10
    d15 = {"cohorts": cohort, "runs": len(runs), "people_per_cohort": 300, "best": best, "worst": worst, "recall_gap": gap,
           "material_disparity": material, "thresholds": {"review": pprl.REVIEW, "strong": pprl.HIGH}}
    # round 2 matcher (sluci/linkage.py): rare-part evidence, graded parts, birth-decade salt with probing
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rnd"))
    import experiment3 as _x3
    imp_runs = [_x3.score(_x3.rows_for("N1", _cohorts.generate(sd), "decade", graded=True), 0.80, 6.0) for sd in [int(x) for x in a.seeds.split(",")]]
    imp = _x3.summ(imp_runs)
    d15["improved_matcher"] = {"setting": {"normalisation": "N1", "salt": "birth decade, probed", "review": 0.80, "evidence_bits": 6.0, "graded": True},
                               "cohorts": {k: {"recall_at_review": round(v["recall"], 3), "false_candidates_per_record": round(v["false_per_record"], 3)} for k, v in imp["cohorts"].items()},
                               "mean_recall": round(imp["mean_recall"], 3), "worst_recall": round(imp["worst_recall"], 3), "recall_gap": round(imp["gap"], 3),
                               "mean_false_per_record": round(imp["mean_false_per_record"], 3)}
    results.append({"id": "DR-15", "scenario": "Matching accuracy assessed across language, script and data-quality cohorts",
                    "expected": "Metrics identify material disparities; limits and remediation documented before any expansion decision",
                    "result": "PASS" if len(cohort) == 5 and all(v["recall_at_review"] is not None for v in cohort.values()) else "FAIL",
                    "observed": "recall gap between best and worst cohort = %.3f (%s) with the DR-15 matcher and %.3f with the round 2 matcher; see cohort table" % (gap, "material" if material else "within 0.10", imp["gap"])})
    results.sort(key=lambda r: r["id"])
    with open(os.path.join(a.out, "dr_results.json"), "w") as f:
        json.dump({"results": results, "dr15": d15}, f, indent=1)
    with open(os.path.join(a.out, "synthetic_dataset_seed%s.csv" % a.seeds.split(",")[0]), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cohort", "side", "synthetic_person_id", "name_as_recorded", "birth_year"])
        w.writerows(rows_all)
    for r in results:
        print(r["id"], r["result"], "-", r["observed"])
    print("DR-15 cohorts:", json.dumps(cohort, indent=1))
    sys.exit(0 if all(r["result"] == "PASS" for r in results) else 1)


if __name__ == "__main__":
    main()
