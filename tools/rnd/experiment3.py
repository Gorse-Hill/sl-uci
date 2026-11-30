"""R&D round 2: rare-part weighting (evidence in bits) and a coarse, optional salt.
    python tools/rnd/experiment3.py --out docs/rnd"""
import argparse, itertools, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "tools", "dr"))
import cohorts                      # noqa: E402
from sluci import linkage as L      # noqa: E402

TUNE, TEST = (101, 102), (11, 22, 33)


def rows_for(norm, data, salt_mode, floor=0.78, graded=False):
    out = {}
    for label, (A, B) in data.items():
        freq, n = L.part_freq(A, norm)
        if salt_mode == "none":
            EB = [L.encode_w(r["parts"], norm, freq, n) for r in B]
            EA = [[L.encode_w(r["parts"], norm, freq, n)] for r in A]
        else:
            EB = [L.encode_w(r["parts"], norm, freq, n, salt=L.bucket(r["year"])) for r in B]
            EA = [[L.encode_w(r["parts"], norm, freq, n, salt=s) for s in L.probe_salts(r["year"])] for r in A]
        rows = []
        for ia, probes in enumerate(EA):
            for ib, fb in enumerate(EB):
                best = (0.0, 0.0)
                for fa in probes:
                    sc = L.part_score_w(fa, fb, graded)
                    if sc[0] > best[0]:
                        best = sc
                if best[0] >= floor:
                    rows.append((A[ia]["pid"] == B[ib]["pid"], best[0], best[1], A[ia]["year"], B[ib]["year"], ia))
        out[label] = (rows, len(A))
    return out


def score(table, review, e_min):
    res = {}
    for label, (rows, n) in table.items():
        hit, fc = set(), 0
        for same, s, ev, ya, yb, ia in rows:
            v = L.decide_w(s, ev, ya, yb, review, e_min)
            if v in ("no_candidate", "conflict"):
                continue
            if same:
                hit.add(ia)
            else:
                fc += 1
        res[label] = {"recall": len(hit) / n, "false_per_record": fc / n}
    return res


def summ(per):
    labs = per[0].keys()
    agg = {l: {k: sum(p[l][k] for p in per) / len(per) for k in ("recall", "false_per_record")} for l in labs}
    r = [v["recall"] for v in agg.values()]
    return {"cohorts": agg, "mean_recall": sum(r) / len(r), "worst_recall": min(r), "gap": max(r) - min(r),
            "mean_false_per_record": sum(v["false_per_record"] for v in agg.values()) / len(agg)}


GRID = list(itertools.product((0.80, 0.84, 0.88, 0.92), (2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0)))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="docs/rnd"); ap.add_argument("--graded", action="store_true"); ap.add_argument("--salts", default="none,decade"); a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tune = [cohorts.generate(s) for s in TUNE]; test = [cohorts.generate(s) for s in TEST]
    res = {"seeds": list(TEST), "tune_seeds": list(TUNE), "budgets": {}}
    for norm in ("N1", "N2"):
        for mode in a.salts.split(","):
            tt = [rows_for(norm, d, mode, graded=a.graded) for d in tune]
            te = [rows_for(norm, d, mode, graded=a.graded) for d in test]
            for budget in (0.10, 0.20):
                best = None
                for rv, em in GRID:
                    m = summ([score(t, rv, em) for t in tt])
                    if m["mean_false_per_record"] <= budget and (best is None or m["worst_recall"] > best[0]["worst_recall"]):
                        best = (m, rv, em)
                if best is None:
                    res["budgets"]["%s|%s|%.2f" % (norm, mode, budget)] = None
                    print(norm, mode, budget, "no setting within budget", flush=True)
                    continue
                r = summ([score(t, best[1], best[2]) for t in te])
                r["setting"] = {"normalisation": norm, "salt": mode, "review": best[1], "evidence_bits": best[2], "false_budget": budget}
                r["tune_worst_recall"] = best[0]["worst_recall"]; r["tune_false"] = best[0]["mean_false_per_record"]
                res["budgets"]["%s|%s|%.2f" % (norm, mode, budget)] = r
                print("%s salt=%-6s budget %.2f -> review %.2f bits %4.1f | test mean %.3f worst %.3f gap %.3f false %.3f" % (norm, mode, budget, best[1], best[2], r["mean_recall"], r["worst_recall"], r["gap"], r["mean_false_per_record"]), flush=True)
    json.dump(res, open(os.path.join(a.out, "rnd4_graded_evidence.json" if a.graded else "rnd3_weighted_salt.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
