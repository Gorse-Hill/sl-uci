"""R&D experiment 1: can better candidate matching narrow the cohort gap measured in DR-15?

Tuning seeds and test seeds are different, so the reported figures come from data the thresholds never saw.
    python tools/rnd/experiment.py --out rnd_out"""
import argparse
import itertools
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools", "dr"))
import cohorts          # noqa: E402
import pprl as base     # noqa: E402
from sluci import linkage as L   # noqa: E402

TUNE_SEEDS, TEST_SEEDS = (101, 102), (11, 22, 33)


def pair_table(norm, data, salt=False, floor=0.66):
    """Score every cross pair once; keep pairs whose part score reaches `floor`. Threshold sweeps then reuse the table."""
    table = {}
    for label, (A, B) in data.items():
        enc = lambda r: L.encode(r["parts"], norm, salt=str(r["year"]) if (salt and r["year"]) else "")
        EA, EB = [enc(r) for r in A], [enc(r) for r in B]
        rows = []
        for ia, fa in enumerate(EA):
            for ib, fb in enumerate(EB):
                s, st = L.part_score(fa, fb)
                if s >= floor:
                    rows.append((A[ia]["pid"] == B[ib]["pid"], s, st, min(len(fa), len(fb)), A[ia]["year"], B[ib]["year"], ia))
        table[label] = (rows, len(A))
    return table


def score_table(table, review, high, rule="pairs"):
    out = {}
    for label, (rows, n) in table.items():
        hit, false_c, strong, strong_true = set(), 0, 0, 0
        for same, s, st, npart, ya, yb, ia in rows:
            v = L.decide(s, st, npart, ya, yb, review, high, rule=rule)
            if v in ("no_candidate", "conflict"):
                continue
            if same:
                hit.add(ia)
            else:
                false_c += 1
            if v == "strong_candidate":
                strong += 1
                strong_true += same
        out[label] = {"recall": len(hit) / n, "false_per_record": false_c / n, "strong_precision": (strong_true / strong) if strong else None}
    return out


def baseline_table(data):
    out = {}
    for label, (A, B) in data.items():
        EA = [dict(r, bloom=base.bloom(r["parts"])) for r in A]
        EB = [dict(r, bloom=base.bloom(r["parts"])) for r in B]
        hit, false_c, strong, strong_true = set(), 0, 0, 0
        for ia, a in enumerate(EA):
            for b in EB:
                v, _ = base.verdict(a, b)
                if v in ("no_candidate", "conflict"):
                    continue
                same = a["pid"] == b["pid"]
                if same:
                    hit.add(ia)
                else:
                    false_c += 1
                if v == "strong_candidate":
                    strong += 1
                    strong_true += same
        out[label] = {"recall": len(hit) / len(A), "false_per_record": false_c / len(A), "strong_precision": (strong_true / strong) if strong else None}
    return out


def summarise(per_seed):
    labels = per_seed[0].keys()
    agg = {}
    for lab in labels:
        agg[lab] = {}
        for k in ("recall", "false_per_record", "strong_precision"):
            vals = [s[lab][k] for s in per_seed if s[lab][k] is not None]
            agg[lab][k] = sum(vals) / len(vals) if vals else None
    rec = [v["recall"] for v in agg.values()]
    return {"cohorts": agg, "mean_recall": sum(rec) / len(rec), "worst_recall": min(rec), "best_recall": max(rec), "gap": max(rec) - min(rec),
            "mean_false_per_record": sum(v["false_per_record"] for v in agg.values()) / len(agg)}


POINTS = (
    ("A  part-level, N1, plain score, review 0.88", "N1", 0.88, "plain"),
    ("B  part-level, N1, two-part evidence, review 0.84", "N1", 0.84, "pairs"),
    ("C  part-level, N2, plain score, review 0.88", "N2", 0.88, "plain"),
    ("D  part-level, N2, two-part evidence, review 0.88", "N2", 0.88, "pairs"),
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="rnd_out")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    test = [cohorts.generate(sd) for sd in TEST_SEEDS]
    res = {"seeds": list(TEST_SEEDS), "baseline: harness v0.4, record-level Bloom": summarise([baseline_table(d) for d in test])}
    tables = {n: [pair_table(n, d, False, floor=0.80) for d in test] for n in ("N1", "N2")}
    for label, norm, review, rule in POINTS:
        r = summarise([score_table(t, review, 0.96, rule) for t in tables[norm]])
        r["setting"] = {"normalisation": norm, "review": review, "rule": rule}
        res[label] = r
    json.dump(res, open(os.path.join(a.out, "rnd1_matching.json"), "w"), indent=1)
    for k, v in res.items():
        if k != "seeds":
            print("%-52s mean %.3f worst %.3f gap %.3f false/rec %.3f" % (k, v["mean_recall"], v["worst_recall"], v["gap"], v["mean_false_per_record"]))


if __name__ == "__main__":
    main()
