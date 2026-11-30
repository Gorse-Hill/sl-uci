import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "tools", "dr"))
from sluci import linkage as L
import cohorts


class TestLinkage(unittest.TestCase):
    def enc(self, parts, year=None, norm="N1"):
        return {"enc": L.encode(parts, norm), "year": year}

    def test_same_person_variant_spelling_is_candidate(self):
        v, _ = L.compare(self.enc(["Mohamed", "Ahmed", "Hassan"], 1985), self.enc(["Muxamed", "Axmed", "Xasan"], 1985))
        self.assertIn(v, ("review", "strong_candidate"))

    def test_dropped_part_does_not_lower_score(self):
        s, _ = L.part_score(L.encode(["Mohamed", "Ahmed"]), L.encode(["Mohamed", "Ahmed", "Hassan"]))
        self.assertGreaterEqual(s, 0.99)

    def test_year_conflict(self):
        v, _ = L.compare(self.enc(["Mohamed", "Ahmed"], 1960), self.enc(["Mohamed", "Ahmed"], 1990))
        self.assertEqual(v, "conflict")

    def test_single_shared_common_part_is_not_a_candidate(self):
        v, _ = L.compare(self.enc(["Mohamed", "Ahmed"], 1980), self.enc(["Mohamed", "Farah"], 1980))
        self.assertEqual(v, "no_candidate")

    def test_salt_changes_filters(self):
        self.assertNotEqual(L.encode(["Mohamed"], "N1", salt="1985"), L.encode(["Mohamed"], "N1", salt="1986"))

    def test_cohort_generation_is_repeatable(self):
        a, b = cohorts.generate(11), cohorts.generate(11)
        k = next(iter(a))
        self.assertEqual(a[k][0][0]["parts"], b[k][0][0]["parts"])


if __name__ == "__main__":
    unittest.main()


class TestRoundTwo(unittest.TestCase):
    def setUp(self):
        recs = [{"parts": ["Mohamed", "Ahmed"]}] * 20 + [{"parts": ["Mohamed", "Zeynab"]}] * 5 + [{"parts": ["Idil", "Warsame"]}]
        self.freq, self.n = L.part_freq(recs, "N1")

    def test_rare_part_weighs_more(self):
        self.assertGreater(L.weight(L.norm1("Warsame"), self.freq, self.n), L.weight(L.norm1("Mohamed"), self.freq, self.n))

    def test_common_parts_alone_do_not_reach_evidence(self):
        a = L.encode_w(["Mohamed", "Ahmed"], "N1", self.freq, self.n); b = L.encode_w(["Mohamed", "Ahmed"], "N1", self.freq, self.n)
        s, ev = L.part_score_w(a, b)
        self.assertEqual(L.decide_w(s, ev, None, None, 0.84, 6.0), "no_candidate")

    def test_rare_part_reaches_evidence(self):
        a = L.encode_w(["Idil", "Warsame"], "N1", self.freq, self.n); s, ev = L.part_score_w(a, a)
        self.assertEqual(L.decide_w(s, ev, 1990, 1991, 0.84, 6.0), "review")

    def test_decade_salt_probes(self):
        self.assertIn("198", L.probe_salts(1985)); self.assertIn("199", L.probe_salts(1989)); self.assertIn("NA", L.probe_salts(1985))
        self.assertGreater(len(L.probe_salts(None)), 10)

    def test_decade_salt_matches_across_year_noise(self):
        sa = L.encode_w(["Idil", "Warsame"], "N1", self.freq, self.n, salt=L.bucket(1986))
        sb = L.encode_w(["Idil", "Warsame"], "N1", self.freq, self.n, salt="198")
        self.assertEqual(sa, sb)
