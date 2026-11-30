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
