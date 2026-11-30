import json, os, sys
os.environ["KIT_HEADER"] = "RESEARCH AND DEVELOPMENT REPORT"
os.environ["KIT_FOOTER"] = "SL-UCI Controlled Design  •  AGT-SLUCI-RND-001  •  v1.1 · %s  •  Page "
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
 ["Reference", "AGT-SLUCI-RND-001"], ["Version / date", "1.1  |  %s" % DATE],
 ["Follows", "DR-15 cohort accuracy, AGT-SLUCI-DRT-001"],
 ["Code", "sluci/linkage.py, tools/rnd/experiment.py, experiment3.py, frequency_attack.py, salting_cost.py, tools/pilot/pilot_calibrate.py, make_stand_in.py"],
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
 "Round 2 (sections 7 to 10) ran the three follow-ups: a rare-part weighted score, a coarse optional salt and a pilot calibration kit.",
])
R2 = json.load(open(R + "rnd3_weighted_salt.json"))["budgets"]; G = json.load(open(R + "rnd5_graded_decade.json"))["budgets"]; G0 = json.load(open(R + "rnd4_graded_evidence.json"))["budgets"]
DR2 = json.load(open(R + "dr_results_round2.json"))["dr15"]["improved_matcher"]
pc10 = json.load(open(R + "pilot_stand_in_calibration_b010.json")); pc20 = json.load(open(R + "pilot_stand_in_calibration_b020.json"))
H1("7. Round 2: rare-part weighting", brk=True)
P("Round 1 counted every matching name part the same. In a population where Mohamed and Ahmed are everywhere, two records that agree on those parts say little. Round 2 gives each part a weight in bits, log2 of the register size over how many records carry that part, so a part held by one record in a hundred carries about 6.6 bits and one held by one in five carries about 2.3. The candidate test adds the bits of the strong matching parts, adds 3 bits when birth years are within one year, and asks for an evidence total before a pair reaches review. The weights come from the institution's own register and stay institution-side.")
P("Thresholds were chosen on seeds 101 and 102 for each false-candidate budget, then scored on seeds 11, 22 and 33.")
def r2row(name, d):
    return [name, "%.1f%%" % (100 * d["mean_recall"]), "%.1f%%" % (100 * d["worst_recall"]), "%.1f" % (100 * d["gap"]), "%.3f" % d["mean_false_per_record"], "%.2f / %.0f bits" % (d["setting"]["review"], d["setting"]["evidence_bits"])]
rows = [["Round 1 baseline (DR-15)", "%.1f%%" % (100 * m["baseline: harness v0.4, record-level Bloom"]["mean_recall"]), "%.1f%%" % (100 * m["baseline: harness v0.4, record-level Bloom"]["worst_recall"]), "34.1", "0.051", "0.78 / none"],
        r2row("Weighted, N1, budget 0.10", R2["N1|none|0.10"]), r2row("Weighted, N1, budget 0.20", R2["N1|none|0.20"]),
        r2row("Weighted, N2, budget 0.10", R2["N2|none|0.10"]), r2row("Graded parts, N1, budget 0.10", G0["N1|none|0.10"]), r2row("Graded parts, N1, budget 0.20", G0["N1|none|0.20"])]
table(["Setting", "Mean recall", "Worst cohort", "Gap (points)", "False per record", "Review / evidence"], rows, [0.30, 0.13, 0.13, 0.12, 0.14, 0.18], size=8.5)
P("")
bullets([
 "At the same false-candidate level the round 1 matcher produced (0.05 to 0.10 per record), the weighted score lifts mean recall from 72.6% to 86.5%. Round 1 reached its recall gains only by accepting 0.18 to 0.62 false candidates per record.",
 "Graded part evidence counts a part with one typo for most of its weight instead of dropping it. That adds about four points of mean recall at the 0.10 budget and brings entry errors close to the other cohorts.",
 "Normalisation N1 with graded evidence is the best setting on both budgets. N2 loses on precision because collapsing vowels makes short unrelated names alike.",
 "At the 0.20 budget the worst cohort reaches %.1f%% and the gap narrows to %.1f points. At the 0.10 budget the worst cohort is the sparse-record cohort at %.1f%%." % (100 * G0["N1|none|0.20"]["worst_recall"], 100 * G0["N1|none|0.20"]["gap"], 100 * G0["N1|none|0.10"]["worst_recall"]),
])
H1("8. Round 2: coarse and optional salt")
P("Round 1 showed that salting with exact birth year flattens name frequency and costs recall where a year is missing. Round 2 salts with the birth decade instead. The stored record carries its decade, or NA when no year is held. A query record tries its own decade, the neighbouring decade when it is born in the first or last year of a decade, NA, and, when it has no year, every decade from the 1900s to the 2020s. Only the query side probes, and probes are transient.")
fr = json.load(open(R + "rnd2_frequency.json"))
table(["Encoding", "Distinct filters", "First part guessed by frequency ranking", "Largest filter share"], [
 ["Keyed, no salt", "%.0f" % fr["plain"]["distinct_filters"], "%.1f%%" % (100 * fr["plain"]["guessed"]), "%.1f%%" % (100 * fr["plain"]["top_filter_share"])],
 ["Keyed, salt = birth decade", "%.0f" % fr["salted_by_birth_decade"]["distinct_filters"], "%.1f%%" % (100 * fr["salted_by_birth_decade"]["guessed"]), "%.1f%%" % (100 * fr["salted_by_birth_decade"]["top_filter_share"])],
 ["Keyed, salt = exact birth year", "%.0f" % fr["salted_by_birth_year"]["distinct_filters"], "%.1f%%" % (100 * fr["salted_by_birth_year"]["guessed"]), "%.1f%%" % (100 * fr["salted_by_birth_year"]["top_filter_share"])],
], [0.34, 0.16, 0.32, 0.18], size=9)
P("")
rows = [["Weighted, N1, budget 0.10", "%.1f%%" % (100 * R2["N1|none|0.10"]["mean_recall"]), "%.1f%%" % (100 * R2["N1|decade|0.10"]["mean_recall"]), "%.1f%%" % (100 * R2["N1|none|0.10"]["worst_recall"]), "%.1f%%" % (100 * R2["N1|decade|0.10"]["worst_recall"])],
        ["Weighted, N1, budget 0.20", "%.1f%%" % (100 * R2["N1|none|0.20"]["mean_recall"]), "%.1f%%" % (100 * R2["N1|decade|0.20"]["mean_recall"]), "%.1f%%" % (100 * R2["N1|none|0.20"]["worst_recall"]), "%.1f%%" % (100 * R2["N1|decade|0.20"]["worst_recall"])],
        ["Graded, N1, budget 0.10", "%.1f%%" % (100 * G0["N1|none|0.10"]["mean_recall"]), "%.1f%%" % (100 * G["N1|decade|0.10"]["mean_recall"]), "%.1f%%" % (100 * G0["N1|none|0.10"]["worst_recall"]), "%.1f%%" % (100 * G["N1|decade|0.10"]["worst_recall"])],
        ["Graded, N1, budget 0.20", "%.1f%%" % (100 * G0["N1|none|0.20"]["mean_recall"]), "%.1f%%" % (100 * G["N1|decade|0.20"]["mean_recall"]), "%.1f%%" % (100 * G0["N1|none|0.20"]["worst_recall"]), "%.1f%%" % (100 * G["N1|decade|0.20"]["worst_recall"])]]
table(["Setting", "Mean recall, no salt", "Mean recall, decade salt", "Worst cohort, no salt", "Worst cohort, decade salt"], rows, [0.32, 0.17, 0.17, 0.17, 0.17], size=8.5)
P("")
P("The decade salt takes frequency re-identification of the first name part from 91.3% to 3.3% and leaves recall within one point of the unsalted matcher, against the 17 to 45 point loss from salting by exact year. The probing step is what removes the loss for missing years.")
H1("9. Round 2: pilot calibration kit")
P("Real name pairs from the pilot are the right data for the final thresholds, and the kit that reads them is built and tested. tools/pilot/pilot_calibrate.py takes one CSV with the columns side, person_key, consent_ref, name_parts, birth_year and cohort_tag, leaves out rows that carry no consent_ref and reports how many, and writes a grid of review threshold and evidence bits with recall and false candidates per record, overall and by cohort tag, plus the recommended setting for a stated false-candidate budget. Names are read into memory for the run and are not written to the output.")
bullets([
 "Consent register: docs/rnd/pilot_consent_register_template.csv holds consent_ref, person_key, date_of_consent, scope, withdrawal_date and deidentified_on. A withdrawal date removes that person's rows from the next run.",
 "De-identification: the pilot unit assigns person_key, drops addresses, phone numbers and document numbers, and keeps only name parts and birth year. The sample stays inside the pilot unit's environment and only the calibration JSON leaves it.",
 "Sample size: the stand-in run uses 100 people per cohort tag. A pilot file of that size gives the grid enough pairs to rank settings, and a larger file narrows the interval around each recall figure.",
 "Stand-in run: docs/rnd/pilot_stand_in_sample.csv is synthetic and carries the consent_ref value SYNTHETIC-STAND-IN. It shows the kit working end to end and produces the tables below. It is a rehearsal of the pilot file and gives no information about real names.",
])
rows = []
for b, pc in (("0.10", pc10), ("0.20", pc20)):
    g = pc["recommended"]
    rows.append([b, "%.2f / %.0f bits" % (g["review"], g["evidence_bits"]), "%.1f%%" % (100 * g["recall"]), "%.3f" % g["false_per_record"]] + ["%.0f%%" % (100 * g["recall_by_tag"][t]) for t in ("C1", "C2", "C3", "C4", "C5")])
table(["Budget", "Setting", "Recall", "False per record", "C1", "C2", "C3", "C4", "C5"], rows, [0.09, 0.19, 0.1, 0.12, 0.1, 0.1, 0.1, 0.1, 0.1], size=8.5)
H1("10. Result in the build and what remains")
rows = [[k[:2] if False else k, "%.1f%%" % (100 * v["recall_at_review"]), "%.3f" % v["false_candidates_per_record"]] for k, v in DR2["cohorts"].items()]
P("DR-15 in the harness now reports both matchers. The round 2 matcher uses N1, graded evidence, the birth-decade salt with probing, review 0.80 and 6 evidence bits.")
table(["Cohort", "Recall at review", "False candidates per record"], rows, [0.6, 0.2, 0.2], size=9)
P("")
box("RESULT", [
 "DR-15 gap between best and worst cohort: 34.1 points with the DR-15 matcher, %.1f points with the round 2 matcher. Mean recall %.1f%%, worst cohort %.1f%%, mean false candidates %.2f per record." % (100 * DR2["recall_gap"], 100 * DR2["mean_recall"], 100 * DR2["worst_recall"], DR2["mean_false_per_record"]),
 "Frequency re-identification of the first name part: 91.3% without salt, 3.3% with the decade salt.",
 "The sparse-record cohort is the lowest: records with one name part and no birth year carry few bits of evidence, so the matcher raises them as many candidates to a person instead of fewer, firmer ones. The path to close the remaining gap is more fields on the record at issue time, such as a second name part or a birth year, which the duplicate check on a new issue can ask for.",
 "Code: sluci/linkage.py, tools/rnd, tools/pilot. Tests: 51, all passing. The registry still holds no names.",
])
P("Real-sample calibration runs as soon as the consented pilot file is supplied. The kit takes that file as it is and returns the thresholds the pilot data supports.")
doc.save("/home/claude/work/out/SL-UCI_RnD_Report_v1.1.docx")
