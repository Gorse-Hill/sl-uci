import json, os, sys
os.environ["KIT_HEADER"] = "PILOT CALIBRATION SAMPLE PROTOCOL"
os.environ["KIT_FOOTER"] = "SL-UCI Controlled Design  •  AGT-SLUCI-PCS-001  •  v1.0 · %s  •  Page "
sys.path.insert(0, "/home/claude/work/evidence")
from kit import *
R = "/home/claude/work/sluci04/docs/rnd/"
i6 = json.load(open(R + "rnd6_intake_fields.json")); cal = json.load(open(R + "pilot_stand_in_calibration_b010.json"))
sz = cal["people_for_plus_minus_5_points_by_expected_recall"]
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.add_run().add_picture("/home/claude/work/sluci/static/logo-full.png", width=Mm(70))
for text, size, color in (("PILOT CALIBRATION SAMPLE PROTOCOL", 11, BLUE), ("A consented name sample for the matcher thresholds", 22, NAVY), ("Somaliland Unique Client Identifier (SL-UCI)", 13, BLUE)):
    q = doc.add_paragraph(); q.alignment = WD_ALIGN_PARAGRAPH.CENTER; q.paragraph_format.space_after = Pt(6); runs(q, text, size=size, color=color, bold=True)
doc.add_paragraph()
table(["DOCUMENT CONTROL", "DETAIL"], [
 ["Reference", "AGT-SLUCI-PCS-001"], ["Version / date", "1.0  |  %s" % DATE],
 ["Supports", "AGT-SLUCI-RND-001 v1.1, sections 7 to 10"],
 ["Tool", "tools/pilot/pilot_calibrate.py, with templates in docs/rnd"],
 ["Output", "One calibration JSON file with the review threshold and evidence bits the pilot data supports, recall with 95% intervals, and false candidates per record"],
], [0.25, 0.75], size=9.5)
H1("1. Purpose", brk=True)
P("The matcher settings in the R&D report come from synthetic names. A small sample of real name pairs from two participating institutions sets the final thresholds for Somali spellings, transliteration and typing habits as they occur in pilot registers. The sample is run once, inside the pilot unit's environment, and only the calibration JSON leaves it.")
H1("2. What the sample file holds")
table(["Column", "Content"], [
 ["side", "A or B, the two source systems whose records are compared"],
 ["person_key", "A label the pilot unit assigns so both records of one person share it. It carries no meaning outside the file"],
 ["consent_ref", "The entry in the consent register for that person"],
 ["name_parts", "The name parts joined by a vertical bar, as the institution recorded them"],
 ["birth_year", "Year only, blank when the institution holds none"],
 ["cohort_tag", "Optional label for the record type, such as sparse or transliterated, so recall is reported per group"],
], [0.22, 0.78], size=9)
P("")
P("The file holds no addresses, telephone numbers, document numbers, photographs or sectoral data. The calibration tool leaves out any row that has no consent_ref and prints how many rows it left out.")
H1("3. Consent")
P("The consent register records, for each person, the consent_ref, person_key, date_of_consent, scope, withdrawal_date and deidentified_on. The template is docs/rnd/pilot_consent_register_template.csv. The statement read to each participant, in Somali or English, is below.")
box("PARTICIPANT STATEMENT", [
 "The programme is testing how well name spellings from two registers can be lined up so that people are not given two reference numbers by mistake.",
 "If you agree, your name as written in the two registers and your birth year are placed in a small test file kept by the pilot unit. Nothing else from your record is included.",
 "The file is used once to set matching thresholds. The results describe groups of spellings. They do not describe you.",
 "You can say no and receive the same service. You can withdraw at any time, and your rows are removed before the next run.",
], fill="EAF1FB", edge="0B5CAD")
H1("4. Handling")
bullets([
 "The pilot unit builds the file from the two registers, assigns person_key, and strips every other field before the file is saved.",
 "The file stays in the pilot unit's environment. It is deleted when the calibration JSON has been accepted, and the register records the deletion date in deidentified_on.",
 "The calibration JSON holds counts, thresholds and recall figures. It holds no names.",
 "A withdrawal date on the register removes that person's rows from the next run.",
])
H1("5. Sample size")
P("Recall is reported with a 95% Wilson interval. The number of people per cohort tag that gives a plus or minus 5 point interval depends on the recall expected for that tag:")
table(["Expected recall", "People per cohort tag"], [["50%", str(sz["0.5"])], ["70%", str(sz["0.7"])], ["85%", str(sz["0.85"])], ["95%", str(sz["0.95"])]], [0.5, 0.5], size=9.5)
P("")
P("A pilot file of 200 people per tag gives the best-performing tags an interval of about plus or minus 5 points or tighter, and the sparse tag an interval of about plus or minus 7. Smaller files still rank the settings, with wider intervals, and the tool prints the interval for every setting so the width is visible.")
H1("6. Running it")
bullets([
 "Check the file against the template: python tools/pilot/pilot_calibrate.py --in sample.csv --out calibration.json --budget 0.10",
 "The budget is the false candidates a reviewer sees per record. 0.10 is one false candidate for every ten records, 0.20 is one for every five.",
 "The output names the recommended review threshold and evidence bits, the recall by cohort tag, and a full grid for the programme to read.",
 "A rehearsal on the synthetic stand-in (docs/rnd/pilot_stand_in_sample.csv, consent_ref SYNTHETIC-STAND-IN) confirms the pipeline end to end. At budget 0.10 it recommends review %.2f with %.0f evidence bits and recall %.1f%% (95%% interval %.1f to %.1f%%)." % (cal["recommended"]["review"], cal["recommended"]["evidence_bits"], 100 * cal["recommended"]["recall"], 100 * cal["recommended"]["recall_ci95"][0], 100 * cal["recommended"]["recall_ci95"][1]),
])
H1("7. Sparse records: what intake changes")
P("The sparse cohort, records with one or two name parts and often no birth year, had the lowest recall and the most false candidates. Re-running that cohort with one more field collected at issue time shows how much the intake form carries:")
table(["Scenario", "Recall at review", "False candidates per record"], [[k, "%.1f%%" % (100 * v["recall"]), "%.3f" % v["false_per_record"]] for k, v in i6.items()], [0.55, 0.2, 0.25], size=9)
P("")
P("The service now takes intake_evidence on a new issue, two counts and no names: name_part_count and birth_year_present. The reply carries an intake level, complete, adequate or sparse, and a collect list that names the missing items. The level is written to the audit record, so the programme can follow the share of sparse issues by institution over time.")
H1("8. Publishing the repository")
P("The repository is committed on branch main. scripts/publish_to_github.sh creates the public repository Gorse-Hill/sl-uci and pushes it in one step after gh auth login on a machine with GitHub access. The same repository is also in sl-uci.bundle, which git clone can read directly.")
doc.save("/home/claude/work/out/SL-UCI_Pilot_Calibration_Protocol_v1.0.docx")
