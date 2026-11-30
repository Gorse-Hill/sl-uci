"""R&D round 3: what intake fields close the sparse-record gap?
The sparse cohort (C4) is re-generated with one extra field collected at issue time and scored with the round 2 matcher
(N1, graded evidence, review 0.80, 6 bits).
    python tools/rnd/experiment6.py --out docs/rnd"""
import argparse, json, os, random, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "tools", "dr")); sys.path.insert(0, os.path.join(ROOT, "tools", "rnd"))
import cohorts, experiment3 as X     # noqa: E402

BASE = cohorts.COHORTS["C4 Sparse records (missing parts, no birth year)"]
SCEN = {
    "Sparse as recorded today": {},
    "Birth year collected at issue": {"year_missing": 0.0},
    "Third name part collected at issue": {"drop_gf": 0.05, "drop_f": 0.02},
    "Birth year and all name parts collected": {"year_missing": 0.0, "drop_gf": 0.05, "drop_f": 0.02},
}


def gen(seed, cfg, n=300):
    rnd = random.Random(seed); V = cohorts.pool(rnd); keys = list(V)
    w = [1 / (i + 1) ** 0.8 for i in range(len(keys))]
    people = [{"pid": i, "names": tuple(rnd.choices(keys, w, k=3)), "year": rnd.randint(1950, 2024)} for i in range(n)]
    return {"x": ([cohorts.observe(rnd, p, cfg, "a", V) for p in people], [cohorts.observe(rnd, p, cfg, "b", V) for p in people])}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="docs/rnd"); a = ap.parse_args()
    res = {}
    for name, change in SCEN.items():
        cfg = dict(BASE, **change); per = []
        for sd in X.TEST:
            per.append(X.score(X.rows_for("N1", gen(sd, cfg), "none", graded=True), 0.80, 6.0)["x"])
        res[name] = {"recall": sum(p["recall"] for p in per) / len(per), "false_per_record": sum(p["false_per_record"] for p in per) / len(per)}
        print("%-44s recall %.3f  false/rec %.3f" % (name, res[name]["recall"], res[name]["false_per_record"]), flush=True)
    json.dump(res, open(os.path.join(a.out, "rnd6_intake_fields.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
