"""Institution-side candidate matching (research module).

The registry never imports this. It models what participating institutions or a pilot linkage unit would run to
produce review candidates, so the cohort experiments can compare methods. Names are encoded part by part into keyed Bloom
filters and compared with the Dice coefficient. Nothing here links or merges records: a candidate goes to a person."""
import hashlib
import hmac
import re

SECRET = b"linkage-research-secret"


# ------------------------------------------------------------ normalisation levels
def norm0(s):
    """The v0.4 harness rules: doubled letters collapse, x to h, c to a, dh to d, kh to k, q to k."""
    s = re.sub(r"[^a-z]", "", s.lower())
    s = s.replace("dh", "d").replace("kh", "k").replace("x", "h").replace("c", "a").replace("q", "k")
    s = re.sub(r"(.)\1+", r"\1", s)
    s = s.replace("mu", "mo").replace("hamad", "hamed").replace("ammed", "amed")
    return re.sub(r"^aa", "a", s)


def norm1(s):
    """Adds vowel-quality merges seen across Somali Latin and Arabic-derived spellings (u/o, i/e, y/i, sh, ch, ph)."""
    s = norm0(s)
    s = s.replace("sh", "s").replace("ch", "c").replace("ph", "f").replace("th", "t").replace("gh", "g")
    s = s.replace("u", "o").replace("e", "i").replace("y", "i").replace("w", "o")
    return re.sub(r"(.)\1+", r"\1", s)


def norm2(s):
    """Consonant skeleton: every vowel becomes one symbol, so vowel-only differences vanish."""
    s = norm1(s)
    s = re.sub(r"[aoi]", "a", s)
    return re.sub(r"(.)\1+", r"\1", s)


NORMS = {"N0": norm0, "N1": norm1, "N2": norm2}


# ------------------------------------------------------------ encoding
def grams(s, q=2):
    t = "_" + s + "_"
    return {t[i:i + q] for i in range(len(t) - q + 1)}


def bloom(items, bits=512, hashes=10, secret=SECRET):
    v = 0
    for g in items:
        for k in range(hashes):
            h = hmac.new(secret, ("%d:%s" % (k, g)).encode(), hashlib.sha256).digest()
            v |= 1 << (int.from_bytes(h[:4], "big") % bits)
    return v


def dice(a, b):
    pa, pb = a.bit_count(), b.bit_count()
    return 2 * (a & b).bit_count() / (pa + pb) if pa + pb else 0.0


def encode(parts, norm="N1", salt=""):
    """One filter per name part. `salt` mixes an attribute such as birth year into the key to flatten frequency patterns."""
    f = NORMS[norm]
    secret = SECRET + salt.encode()
    return [bloom(grams(f(p)), secret=secret) for p in parts if f(p)]


# ------------------------------------------------------------ comparison
def part_score(fa, fb):
    """Order-free alignment: each part of the shorter record takes its best partner. Dropped parts do not lower the score."""
    short, long_ = (fa, fb) if len(fa) <= len(fb) else (fb, fa)
    if not short:
        return 0.0, 0
    total, strong = 0.0, 0
    for x in short:
        best = max(dice(x, y) for y in long_)
        total += best
        strong += best >= 0.8
    return total / len(short), strong


def decide(score, strong_parts, n_parts, ya, yb, review=0.80, high=0.92, year_gap=5, rule="pairs"):
    """Turn a part score and the year evidence into a verdict.
    rule "pairs": records with two or more parts need two matching parts; one-part records need a birth year within one year.
    rule "plain": the score alone decides (the first research version)."""
    if score < review:
        return "no_candidate"
    if ya and yb and abs(ya - yb) > year_gap:
        return "conflict"
    near = bool(ya and yb and abs(ya - yb) <= 1)
    if rule == "pairs":
        if n_parts >= 2 and strong_parts < 2:
            return "no_candidate"
        if n_parts <= 1 and not near:
            return "no_candidate"
    if near:
        score = min(1.0, score + 0.04)
    if score >= high and strong_parts >= min(2, n_parts) and (n_parts >= 2 or near):
        return "strong_candidate"
    return "review"


def compare(a, b, review=0.80, high=0.92, year_gap=5):
    """a and b: {"enc": [...], "year": int|None}. Returns (verdict, score)."""
    s, strong_parts = part_score(a["enc"], b["enc"])
    return decide(s, strong_parts, min(len(a["enc"]), len(b["enc"])), a.get("year"), b.get("year"), review, high, year_gap), s


# ------------------------------------------------------------ round 2: rare-part weighting and coarse salt
import math
from collections import Counter

DECADE_SPAN = range(190, 203)          # birth decades 1900 to 2020


def part_freq(records, norm="N1"):
    """Frequency of each normalised name part in the institution's own register (plaintext, held institution-side)."""
    f = NORMS[norm]
    c = Counter()
    for r in records:
        for p in set(f(x) for x in r["parts"] if f(x)):
            c[p] += 1
    return c, len(records)


def weight(part_norm, freq, n):
    """Information in a part, in bits: rare parts weigh more than common ones."""
    return max(0.5, math.log2((n + 1) / (freq.get(part_norm, 0) + 1)))


def encode_w(parts, norm, freq, n, salt=""):
    f = NORMS[norm]
    secret = SECRET + salt.encode()
    return [(bloom(grams(f(p)), secret=secret), weight(f(p), freq, n)) for p in parts if f(p)]


def bucket(year, width=10):
    return "NA" if not year else str(year // width)


def probe_salts(year, width=10):
    """Salt values a query record tries against a stored record. A missing year tries every decade."""
    if not year:
        return ["NA"] + [str(d) for d in DECADE_SPAN]
    b = year // width
    out = ["NA", str(b)]
    if year % width == width - 1:
        out.append(str(b + 1))
    if year % width == 0:
        out.append(str(b - 1))
    return out


def part_score_w(fa, fb, graded=False):
    """fa, fb: lists of (filter, weight). Weighted mean of best matches over the shorter side, and the evidence in bits from strong parts."""
    short, long_ = (fa, fb) if len(fa) <= len(fb) else (fb, fa)
    if not short:
        return 0.0, 0.0
    num = den = ev = 0.0
    for x, w in short:
        best = max(dice(x, y) for y, _ in long_)
        num += w * best
        den += w
        if graded:
            ev += w * min(1.0, max(0.0, (best - 0.55) / 0.30))      # a part with one typo still counts for most of its weight
        elif best >= 0.8:
            ev += w
    return num / den, ev


def decide_w(score, evidence, ya, yb, review=0.84, e_min=6.0, year_gap=5, year_bits=3.0):
    if score < review:
        return "no_candidate"
    if ya and yb and abs(ya - yb) > year_gap:
        return "conflict"
    if ya and yb and abs(ya - yb) <= 1:
        evidence += year_bits
    return "review" if evidence >= e_min else "no_candidate"
