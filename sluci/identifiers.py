"""Identifier profiles for SL-UCI.

Profile v1.0 is the active production-design profile (ADR-01): 20 random Crockford base32
characters (100 bits) plus one check symbol computed as a weighted sum modulo 37 over the
37-symbol Crockford check alphabet. Two earlier profiles stay registered for validation only so that
identifiers issued under them keep validating (ADR-12): v1.0-chk32 (the v0.3.1 check, weighted sum
modulo 32) and v0.3 (12 random characters, 60 bits, no check symbol).
"""
import re
import secrets

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32, no I L O U
PREFIX = "SL-UCI-"


CHECK_ALPHABET = ALPHABET + "*~$=U"   # Crockford 37-symbol check alphabet


def _check_char(body: str, modulus: int = 37) -> str:
    """Weighted sum (weights 1..n) modulo `modulus`. A prime modulus detects every single-character
    substitution and every adjacent swap (EV-01); modulus 32 is kept for the legacy profile only."""
    total = 0
    for i, ch in enumerate(body, start=1):
        total += i * ALPHABET.index(ch)
    return CHECK_ALPHABET[total % modulus]


def _group(s: str, n: int = 4) -> str:
    return "-".join(s[i:i + n] for i in range(0, len(s), n))


class Profile:
    def __init__(self, pid, random_chars, group, has_check, issuing=True, note="", modulus=37):
        self.id = pid
        self.random_chars = random_chars
        self.group = group
        self.has_check = has_check
        self.issuing = issuing
        self.note = note
        self.modulus = modulus

    @property
    def entropy_bits(self):
        return self.random_chars * 5

    def generate(self) -> str:
        body = "".join(secrets.choice(ALPHABET) for _ in range(self.random_chars))
        text = _group(body, self.group)
        if self.has_check:
            text += "-" + _check_char(body, self.modulus)
        return PREFIX + text

    def _regex(self):
        groups = self.random_chars // self.group
        core = "-".join(["[0-9A-HJKMNP-TV-Z]{%d}" % self.group] * groups)
        if self.has_check:
            core += "-[0-9A-HJKMNP-TV-Z*~$=U]" if self.modulus == 37 else "-[0-9A-HJKMNP-TV-Z]"
        return re.compile("^" + re.escape(PREFIX) + core + "$")

    def matches(self, uci: str) -> bool:
        if not self._regex().match(uci):
            return False
        if self.has_check:
            body = uci[len(PREFIX):].replace("-", "")
            return _check_char(body[:-1], self.modulus) == body[-1]
        return True


PROFILES = {
    "v1.0": Profile("v1.0", 20, 4, True, issuing=True, note="100-bit production design baseline, modulo-37 check symbol", modulus=37),
    "v1.0-chk32": Profile("v1.0-chk32", 20, 4, True, issuing=False, note="v0.3.1 check symbol (modulo 32), validation only", modulus=32),
    "v0.3": Profile("v0.3", 12, 4, False, issuing=False, note="legacy 60-bit profile, validation only"),
}
ACTIVE_PROFILE = "v1.0"


def generate(profile_id: str = None) -> str:
    p = PROFILES[profile_id or ACTIVE_PROFILE]
    if not p.issuing:
        raise ValueError("profile %s is not an issuing profile" % p.id)
    return p.generate()


def detect_profile(uci: str):
    """Return profile id whose syntax the identifier satisfies, or None."""
    if not isinstance(uci, str):
        return None
    uci = uci.strip().upper()
    for pid, p in PROFILES.items():
        if p.matches(uci):
            return pid
    return None


def normalise(uci: str) -> str:
    return uci.strip().upper()
