"""Calibrate the candidate matcher on a pilot sample.

Input CSV columns: side (A or B, the two source systems), person_key (label the pilot unit assigns so both records of one person share it),
consent_ref (the consent register entry for that person), name_parts (parts joined by |), birth_year (blank if absent), cohort_tag (optional).
Rows without a consent_ref are left out and counted. Output: a grid of review threshold and evidence bits with recall and false candidates per record
overall and per cohort tag, the recommended setting for the stated false-candidate budget, and a data summary. Names are read from the file and held in memory only.
    python tools/pilot/pilot_calibrate.py --in sample.csv --out calibration.json --budget 0.10"""
import argparse, csv, itertools, json, os, sys, collections
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from sluci import linkage as L


def wilson(k, n, z=1.96):
    """95% Wilson interval for a proportion."""
    if not n:
        return None
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(c - h, 3), round(c + h, 3)]


def people_for_margin(p, margin=0.05, z=1.96):
    """People per cohort tag that give a 95% interval of plus or minus `margin` around an expected recall p."""
    return int(round(z * z * p * (1 - p) / (margin * margin) + 0.5))


def load(path):
    A, B, skipped = [], [], 0
    for row in csv.DictReader(open(path, newline="", encoding="utf-8")):
        if not row.get("consent_ref", "").strip():
            skipped += 1
            continue
        rec = {"pid": row["person_key"], "parts": [p for p in row["name_parts"].split("|") if p.strip()],
               "year": int(row["birth_year"]) if row.get("birth_year", "").strip() else None, "tag": row.get("cohort_tag") or "all"}
        (A if row["side"] == "A" else B).append(rec)
    return A, B, skipped


def calibrate(A, B, norm="N1", budget=0.10):
    freq, n = L.part_freq(A, norm)
    EA = [L.encode_w(r["parts"], norm, freq, n) for r in A]
    EB = [L.encode_w(r["parts"], norm, freq, n) for r in B]
    rows = []
    for ia, fa in enumerate(EA):
        for ib, fb in enumerate(EB):
            s, ev = L.part_score_w(fa, fb, graded=True)
            if s >= 0.78:
                rows.append((A[ia]["pid"] == B[ib]["pid"], s, ev, A[ia]["year"], B[ib]["year"], ia))
    truth = {r["pid"] for r in B}
    grid = []
    tags = sorted({r["tag"] for r in A})
    for review, bits in itertools.product((0.80, 0.84, 0.88, 0.92), (2.0, 4.0, 6.0, 8.0, 10.0, 12.0)):
        hit, fc = set(), 0
        for same, s, ev, ya, yb, ia in rows:
            v = L.decide_w(s, ev, ya, yb, review, bits)
            if v in ("no_candidate", "conflict"):
                continue
            if same:
                hit.add(ia)
            else:
                fc += 1
        per = {}
        for t in tags:
            idx = [i for i, r in enumerate(A) if r["tag"] == t and r["pid"] in truth]
            per[t] = sum(1 for i in idx if i in hit) / len(idx) if idx else None
        denom = sum(1 for r in A if r["pid"] in truth)
        grid.append({"recall_ci95": wilson(len(hit), denom), "review": review, "evidence_bits": bits, "recall": len(hit) / denom if denom else None, "false_per_record": fc / len(A), "recall_by_tag": per})
    ok = [g for g in grid if g["false_per_record"] <= budget]
    pick = max(ok, key=lambda g: min(v for v in g["recall_by_tag"].values() if v is not None)) if ok else None
    sizes = {str(p): people_for_margin(p) for p in (0.5, 0.7, 0.85, 0.95)}
    per_tag_n = {t: sum(1 for r in A if r["tag"] == t and r["pid"] in truth) for t in tags}
    return {"people_per_tag": per_tag_n, "people_for_plus_minus_5_points_by_expected_recall": sizes, "records_a": len(A), "records_b": len(B), "people_in_both": len(truth & {r["pid"] for r in A}), "budget": budget,
            "recommended": pick, "grid": grid}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--in", dest="inp", required=True); ap.add_argument("--out", default="calibration.json")
    ap.add_argument("--budget", type=float, default=0.10); ap.add_argument("--norm", default="N1"); a = ap.parse_args()
    A, B, skipped = load(a.inp)
    res = calibrate(A, B, a.norm, a.budget); res["rows_without_consent_ref"] = skipped
    json.dump(res, open(a.out, "w"), indent=1)
    print("records A/B", res["records_a"], res["records_b"], "| left out (no consent_ref):", skipped)
    print("recommended:", json.dumps(res["recommended"]) if res["recommended"] else "no setting within budget; see grid")


if __name__ == "__main__":
    main()
