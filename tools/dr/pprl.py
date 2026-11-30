"""Privacy-preserving record linkage simulator used by the harness (not part of the service).

Names are normalised, split into character bigrams and encoded into a keyed Bloom filter. Two filters are compared with the
Dice coefficient. The service never sees these filters; the harness uses them to produce candidate pairs and then checks
what the service does with them (it never links or merges from a candidate alone)."""
import hashlib
import hmac
import re

BITS, HASHES = 1024, 15
REVIEW, HIGH = 0.78, 0.92        # Dice bands: below REVIEW no candidate, REVIEW..HIGH review, HIGH and above strong candidate


def norm(s):
    s = re.sub(r"[^a-z]", "", s.lower())
    s = s.replace("dh", "d").replace("kh", "k").replace("x", "h").replace("c", "a").replace("q", "k")
    s = re.sub(r"(.)\1+", r"\1", s)
    s = s.replace("mu", "mo").replace("hamad", "hamed").replace("ammed", "amed")
    s = re.sub(r"^aa", "a", s)
    return s


def bloom(parts, secret=b"pprl-demo-secret"):
    text = "".join(norm(p) for p in parts)
    grams = {("_" + text + "_")[i:i + 2] for i in range(len(text) + 1)}
    bits = 0
    for g in grams:
        for k in range(HASHES):
            h = hmac.new(secret, ("%d:%s" % (k, g)).encode(), hashlib.sha256).digest()
            bits |= 1 << (int.from_bytes(h[:4], "big") % BITS)
    return bits


def dice(a, b):
    pa, pb = bin(a).count("1"), bin(b).count("1")
    return 2 * bin(a & b).count("1") / (pa + pb) if pa + pb else 0.0


def verdict(rec_a, rec_b):
    """Compare two records {parts, year, bloom}. Stronger evidence (birth year far apart) outranks name similarity."""
    d = dice(rec_a["bloom"], rec_b["bloom"])
    ya, yb = rec_a.get("year"), rec_b.get("year")
    if d >= REVIEW and ya and yb and abs(ya - yb) > 5:
        return "conflict", d
    if d >= HIGH:
        return "strong_candidate", d
    if d >= REVIEW:
        return "review", d
    return "no_candidate", d
