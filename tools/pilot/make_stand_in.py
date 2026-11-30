"""Write a synthetic stand-in for the pilot sample file, in the exact format pilot_calibrate.py reads.
    python tools/pilot/make_stand_in.py --out pilot_stand_in.csv --people 120"""
import argparse, csv, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "dr"))
import cohorts

ap = argparse.ArgumentParser(); ap.add_argument("--out", default="pilot_stand_in.csv"); ap.add_argument("--people", type=int, default=120); ap.add_argument("--seed", type=int, default=7)
a = ap.parse_args()
data = cohorts.generate(a.seed, a.people)
with open(a.out, "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["side", "person_key", "consent_ref", "name_parts", "birth_year", "cohort_tag"])
    for tag, (A, B) in data.items():
        for side, recs in (("A", A), ("B", B)):
            for r in recs:
                w.writerow([side, "%s-%s" % (tag[:2], r["pid"]), "SYNTHETIC-STAND-IN", "|".join(r["parts"]), r["year"] or "", tag[:2]])
print("wrote", a.out)
