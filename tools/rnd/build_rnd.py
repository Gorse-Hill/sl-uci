import json, os, sys
os.environ["KIT_HEADER"] = "RESEARCH AND DEVELOPMENT REPORT"
os.environ["KIT_FOOTER"] = "SL-UCI Controlled Design  •  AGT-SLUCI-RND-001  •  v1.0 · %s  •  Page "
sys.path.insert(0, "/home/claude/work/evidence")
from kit import *
R = "/home/claude/work/sluci04/docs/rnd/"
m = json.load(open(R + "rnd1_matching.json")); f = json.load(open(R + "rnd2_frequency.json")); sc = json.load(open(R + "rnd2_salting_cost.json"))
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.add_run().add_picture("/home/claude/work/sluci/static/logo-full.png", width=Mm(70))
for text, size, color in (("RESEARCH AND DEVELOPMENT REPORT", 11, BLUE), ("Candidate matching and name-encoding privacy", 22, NAVY), ("Somaliland Unique Client Identifier (SL-UCI)", 13, BLUE)):
    q = doc.add_paragraph(); q.alignment = WD_ALIGN_PARAGRAPH.CENTER; q.paragraph_format.space_after = Pt(6); runs(q, text, size=size, color=color, bold=True)
doc.add_paragraph()
table(["DOCUMENT CONTROL", "DETAIL"], [
 ["Reference", "AGT-SLUCI-RND-001"], ["Version / date", "1.0  |  %s" % DATE],
 ["Follows", "DR-15 cohort accuracy, AGT-SLUCI-DRT-001"],
 ["Code", "sluci/linkage.py, tools/rnd/experiment.py, tools/rnd/frequency_attack.py, tools/rnd/salting_cost.py"],
 ["Data", "Synthetic Somali-style names, 300 people per cohort, five cohorts, test seeds %s" % ", ".join(map(str, m["seeds"]))],
 ["Boundary", "The registry stores no names. Everything here runs on the institution or pilot-unit side and produces review candidates for a person to decide."],
], [0.25, 0.75], size=9.5)
H1("1. Question and short answer", brk=True)
P("DR-15 measured how often a record finds its true match across five spelling and data-quality cohorts. The best cohort reached 92.4% recall and the worst 58.3%, a gap of 34.1 points. This round asked whether a better candidate matcher narrows that gap, what it costs in false candidates, and whether the name encoding leaks name frequency.")
box("RESULT", [
 "Matching by name part with consonant-skeleton normalisation raises the worst-cohort recall from %.1f%% to %.1f%% and mean recall from %.1f%% to %.1f%% on seeds the thresholds never saw." % (100 * m["baseline: harness v0.4, record-level Bloom"]["worst_recall"], 100 * m["C  part-level, N2, plain score, review 0.88"]["worst_recall"], 100 * m["baseline: harness v0.4, record-level Bloom"]["mean_recall"], 100 * m["C  part-level, N2, plain score, review 0.88"]["mean_recall"]),
 "The price is review workload: false candidates per record rise from %.2f to between %.2f and %.2f depending on the setting. The 0.10 budget set for this round is not met by any setting tested." % (m["baseline: harness v0.4, record-level Bloom"]["mean_false_per_record"], m["B  part-level, N1, two-part evidence, review 0.84"]["mean_false_per_record"], m["C  part-level, N2, plain score, review 0.88"]["mean_false_per_record"]),
 "Without a keyed salt, a frequency ranking recovers the first name part of %.0f%% of records. Salting by birth year drops that to %.1f%%, and costs recall where a record has no birth year." % (100 * f["plain"]["guessed"], 100 * f["salted_by_birth_year"]["guessed"]),
])
H1("2. Method")
bullets([
 "Baseline: the DR-15 matcher, one Bloom filter per record built from the whole name, Dice review band at 0.78.",
 "Part-level matcher: one keyed Bloom filter per name part (512 bits, 10 hashes, bigrams). Each part of the shorter record takes its best partner in the longer record, so a dropped part does not lower the score and order does not matter.",
 "Normalisation N1 merges vowel and digraph variants seen across Somali Latin and Arabic-derived spellings. N2 adds a consonant skeleton in which all vowels collapse to one symbol.",
 "Year evidence: a gap over five years is a conflict, a gap of one year or less adds 0.04 to the score. The two-part evidence rule asks two matching parts from records with two or more parts, and a birth year within one year from one-part records.",
 "Tuning used seeds 101 and 102. The table in section 3 uses seeds 11, 22 and 33 only.",
])
H1("3. Matching results")
rows = []
for k in ("baseline: harness v0.4, record-level Bloom", "A  part-level, N1, plain score, review 0.88", "B  part-level, N1, two-part evidence, review 0.84", "C  part-level, N2, plain score, review 0.88", "D  part-level, N2, two-part evidence, review 0.88"):
    v = m[k]; rows.append([k.replace("baseline: harness v0.4, record-level Bloom", "Baseline (DR-15)"), "%.1f%%" % (100 * v["mean_recall"]), "%.1f%%" % (100 * v["worst_recall"]), "%.1f" % (100 * v["gap"]), "%.3f" % v["mean_false_per_record"]])
table(["Setting", "Mean recall", "Worst cohort", "Gap (points)", "False candidates per record"], rows, [0.42, 0.14, 0.14, 0.14, 0.16], size=8.5)
P("")
labels = list(m["baseline: harness v0.4, record-level Bloom"]["cohorts"].keys())
rows = [[l] + ["%.1f%%" % (100 * m[k]["cohorts"][l]["recall"]) for k in ("baseline: harness v0.4, record-level Bloom", "B  part-level, N1, two-part evidence, review 0.84", "C  part-level, N2, plain score, review 0.88", "D  part-level, N2, two-part evidence, review 0.88")] for l in labels]
table(["Cohort", "Baseline", "Setting B", "Setting C", "Setting D"], rows, [0.4, 0.15, 0.15, 0.15, 0.15], size=8.5)
H2("What the numbers say")
bullets([
 "Part-level matching lifts every cohort. The largest gains are on Arabic-script transliteration and variant spellings, where whole-name filters lose most of their overlap.",
 "Normalisation N2 buys recall at a high false-candidate cost, because collapsing vowels makes unrelated short names look alike.",
 "The two-part evidence rule halves false candidates for N1 and N2. It lowers recall on cohorts where one part is damaged, which is where entry errors and sparse records sit.",
 "The gap narrows from 34.1 points to between 16.7 and 24.3 points on unseen seeds. The 10-point gap threshold from DR-15 is not met. On the tuning seeds the best setting reached 8.8 points, and the difference between tuning and test figures shows how much of that was fitted to the tuning data.",
])
H1("4. Name-frequency exposure")
P("A keyed encoding gives identical filters for identical names. An attacker with a public list of name frequencies ranks the filters by count and aligns them with the list. The test applies that attack to the first name part of every record in the standard-spelling cohort.")
table(["Encoding", "Distinct filters", "Distinct names", "First part guessed", "Largest filter share"], [
 ["Keyed, no salt", "%.0f" % f["plain"]["distinct_filters"], "%.0f" % f["plain"]["distinct_names"], "%.1f%%" % (100 * f["plain"]["guessed"]), "%.1f%%" % (100 * f["plain"]["top_filter_share"])],
 ["Keyed, salted by birth year", "%.0f" % f["salted_by_birth_year"]["distinct_filters"], "%.0f" % f["salted_by_birth_year"]["distinct_names"], "%.1f%%" % (100 * f["salted_by_birth_year"]["guessed"]), "%.1f%%" % (100 * f["salted_by_birth_year"]["top_filter_share"])],
], [0.28, 0.17, 0.17, 0.19, 0.19], size=9)
P("")
P("Salting by birth year separates identical names born in different years, so counts flatten. Recall at review threshold 0.84 on seed 11 shows what salting costs:")
a_, b_ = sc["recall_by_cohort"]["no salt"], sc["recall_by_cohort"]["salt = birth year"]
table(["Cohort", "No salt", "Salt = birth year"], [[k, "%.0f%%" % (100 * a_[k]), "%.0f%%" % (100 * b_[k])] for k in a_], [0.4, 0.3, 0.3], size=9)
P("")
P("The loss follows missing or differing birth years. Sparse records fall from 91% to 46%. A salt built from a field the records often lack is a poor fit; a coarser or optional salt, or comparison inside a trusted linkage unit that holds the key, are the options to test next.")
H1("5. Limits of this round")
bullets([
 "The names are synthetic. The pool is small, so common parts collide more than they would in a population with a long tail of rare names. Real false-candidate rates may be lower, and real recall on rare spellings may differ.",
 "Transliteration and typing-error models are written from published patterns, not from a Somaliland population sample. A pilot sample of consented, de-identified name pairs is the way to calibrate them.",
 "The frequency attack uses an attacker with a perfect public ranking and no other data. It measures exposure of the first name part only.",
 "Thresholds were tuned on two seeds and reported on three others. The drop from tuning to test figures is reported in section 3.",
])
H1("6. What this changes in the build")
bullets([
 "sluci/linkage.py holds the part-level matcher with N0 to N2 normalisation, the evidence rules and salt support. The registry does not import it.",
 "tools/rnd holds the three experiments. Running them reproduces every figure in this report and writes JSON to docs/rnd.",
 "Six tests in tests/test_rnd.py cover variant spelling, dropped parts, year conflicts, common-part collisions, salting and repeatable data. The suite now has 46 tests.",
 "Next rounds: a frequency-weighted score that counts rare parts more than common ones, an optional or coarse salt, and a pilot calibration sample.",
])
doc.save("/home/claude/work/out/SL-UCI_RnD_Report_v1.0.docx")
