"""Synthetic cohort generator shared by the DR harness and the R&D experiments. Invented Somali-style names only."""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_names import VARS  # noqa: E402

def pool(rnd, k=300):
    v = dict(VARS)
    cons, vow = "bdfghjklmnrstwy", ["a", "aa", "i", "o", "u", "e"]
    while len(v) < k:
        n = "".join(rnd.choice(cons) + rnd.choice(vow[:4]) for _ in range(rnd.choice([2, 3, 3, 4]))) + rnd.choice(["", "", "n", "r", "d"])
        if n not in v:
            alts = [n.capitalize()]
            if "aa" in n:
                alts.append(n.replace("aa", "a", 1).capitalize())
            elif "a" in n:
                alts.append(n.replace("a", "aa", 1).capitalize())
            if "h" in n:
                alts.append(n.replace("h", "x", 1).capitalize())
            v[n] = list(dict.fromkeys(alts))
    return v


def translit(name, rnd):
    """Script-crossing variation: Latin rendering of an Arabic-script spelling."""
    subs = [("aa", "a"), ("x", "kh"), ("c", "a"), ("dh", "d"), ("o", "u"), ("ii", "i"), ("uu", "u"), ("e", "i"), ("q", "k")]
    n = name.lower()
    for a, b in subs:
        if a in n and rnd.random() < 0.7:
            n = n.replace(a, b)
    return n.capitalize()


COHORTS = {
    "C1 Latin script, standard spellings": dict(side_b="std", drop_gf=0.10, drop_f=0.0, typo=0.02, year_missing=0.10, spell=0.0),
    "C2 Latin script, variant spellings": dict(side_b="variant", drop_gf=0.25, drop_f=0.02, typo=0.05, year_missing=0.15, spell=0.9),
    "C3 Arabic-script transliteration": dict(side_b="translit", drop_gf=0.20, drop_f=0.02, typo=0.05, year_missing=0.15, spell=0.0),
    "C4 Sparse records (missing parts, no birth year)": dict(side_b="variant", drop_gf=0.60, drop_f=0.15, typo=0.05, year_missing=0.50, spell=0.5),
    "C5 Entry errors (typing slips)": dict(side_b="variant", drop_gf=0.20, drop_f=0.02, typo=0.35, year_missing=0.15, spell=0.5),
}


def observe(rnd, person, cfg, side, V):
    parts = []
    for i, k in enumerate(person["names"]):
        if i == 2 and rnd.random() < cfg["drop_gf"]:
            continue
        if i == 1 and rnd.random() < cfg["drop_f"]:
            continue
        v = V[k]
        if side == "a":
            name = v[0]
        elif cfg["side_b"] == "translit":
            name = translit(v[0], rnd)
        else:
            name = rnd.choice(v) if rnd.random() < cfg["spell"] else v[0]
        parts.append(name)
    if rnd.random() < cfg["typo"]:
        j = rnd.randrange(len(parts))
        n = parts[j]
        if len(n) > 3:
            m = rnd.randrange(len(n))
            parts[j] = n[:m] + rnd.choice("abdefghiklmnorstuy") + n[m + 1:]
    year = None if rnd.random() < cfg["year_missing"] else person["year"]
    return {"pid": person["pid"], "parts": parts, "year": year}


def generate(seed_, n=300):
    """Return {cohort label: (records A, records B)}; the same person has the same pid on both sides."""
    rnd = random.Random(seed_)
    V = pool(rnd)
    keys = list(V)
    weights = [1 / (i + 1) ** 0.8 for i in range(len(keys))]
    out = {}
    for label, cfg in COHORTS.items():
        people = [{"pid": i, "names": tuple(rnd.choices(keys, weights, k=3)), "year": rnd.randint(1950, 2024)} for i in range(n)]
        out[label] = ([observe(rnd, p, cfg, "a", V) for p in people], [observe(rnd, p, cfg, "b", V) for p in people])
    return out
