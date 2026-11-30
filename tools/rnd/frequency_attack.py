"""R&D experiment 2: does keyed Bloom encoding of name parts leak name frequency, and does salting by birth year flatten it?

The attacker holds a public list of name parts ranked by frequency and sees the encoded filters. Identical names give identical
filters, so ranking filters by count and aligning with the public ranking guesses names. Score: share of records whose first name part is guessed.
    python tools/rnd/frequency_attack.py --out rnd_out"""
import argparse, collections, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "tools", "dr"))
import cohorts                      # noqa: E402
from sluci import linkage as L      # noqa: E402


def attack(records, norm, salt):
    sf = {False: lambda r: "", True: lambda r: str(r["year"]), "decade": lambda r: L.bucket(r["year"])}[salt]
    enc = [(r["parts"][0], L.encode(r["parts"][:1], norm, salt=sf(r))[0]) for r in records if r["parts"] and r["year"]]
    truth = collections.Counter(n for n, _ in enc)
    public_rank = [n for n, _ in truth.most_common()]
    filt = collections.Counter(f for _, f in enc)
    ranked = [f for f, _ in filt.most_common()]
    guess = {f: public_rank[i] for i, f in enumerate(ranked) if i < len(public_rank)}
    hit = sum(1 for n, f in enc if guess.get(f) == n)
    return {"records": len(enc), "distinct_filters": len(filt), "distinct_names": len(truth), "guessed": hit / len(enc),
            "top_filter_share": filt.most_common(1)[0][1] / len(enc)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="rnd_out"); a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    res = {}
    for seed in (11, 22, 33):
        g = cohorts.generate(seed); A = g[[k for k in g if k.startswith("C1")][0]][0]
        for salt in (False, True, "decade"):
            res.setdefault({False: "plain", True: "salted_by_birth_year", "decade": "salted_by_birth_decade"}[salt], []).append(attack(A, "N1", salt))
    out = {k: {m: sum(x[m] for x in v) / len(v) for m in v[0]} for k, v in res.items()}
    json.dump(out, open(os.path.join(a.out, "rnd2_frequency.json"), "w"), indent=1)
    for k, v in out.items():
        print(k, {m: round(x, 3) for m, x in v.items()})


if __name__ == "__main__":
    main()
