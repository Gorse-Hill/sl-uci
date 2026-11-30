"""Seed synthetic data: purposes, accredited institutions, keys and a small set of synthetic UCIs.
No live data is used; local references below are invented strings."""
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

from . import auth, config, db
from .client import tokenise
from .service import Registry

PURPOSES = [
    ("social_protection_matching", "Social Protection Record Matching", "Catalogue ref SP-01", ["assign", "match", "link", "validate"], 0),
    ("health_record_matching", "Health Record Matching", "Catalogue ref HL-01", ["assign", "match", "link", "validate"], 1),
    ("education_duplicate_check", "Education Enrolment Duplicate Check", "Catalogue ref ED-01", ["assign", "match", "validate"], 0),
    ("format_validation", "Identifier Format Validation", "Catalogue ref GV-01", ["validate"], 0),
]
# Structured legal reference per purpose (ADR-05). Synthetic placeholders: the real instrument is named by the legal basis.
LEGAL = {
    "social_protection_matching": ("Synthetic Social Protection Instrument", "Art. 1"),
    "health_record_matching": ("Synthetic Health Records Instrument", "Art. 1"),
    "education_duplicate_check": ("Synthetic Education Instrument", "Art. 1"),
    "format_validation": ("Synthetic Identifier Instrument", "Art. 1"),
}
# Retention schedule rows with the retention-class field (ADR-08). Periods are draft values.
RETENTION = [
    ("identifier_record", "issue date", "retain, status retired on closure", 1, None),
    ("linkage_token_hash", "last purpose use", "delete after period", 1, 1825),
    ("case_file", "case closure date", "delete after period", 1, 2555),
    ("request_log", "request date", "delete after period", 1, 730),
    ("audit_event", "event date", "retain with signed chain", 0, None),
]
INSTITUTIONS = [
    ("MOH-001", "Ministry of Health", "health", ["assign", "match", "link", "validate", "case_open"],
     ["health_record_matching", "social_protection_matching", "format_validation"]),
    ("MOE-001", "Ministry of Education", "education", ["assign", "match", "validate", "case_open"],
     ["education_duplicate_check", "format_validation"]),
    ("MSP-001", "Social Protection", "social_protection", ["assign", "match", "link", "validate", "case_open"],
     ["social_protection_matching", "format_validation"]),
]


def seed(reset=False, synthetic=60):
    if reset:
        for p in (config.DB_PATH, config.AUDIT_MIRROR_PATH, config.ANCHOR_PATH, config.DEMO_CREDS_PATH,
                  config.DB_PATH + "-wal", config.DB_PATH + "-shm", config.AUDIT_MIRROR_PATH + "-wal",
                  config.AUDIT_MIRROR_PATH + "-shm"):
            if os.path.exists(p):
                os.remove(p)
    reg = Registry()
    creds = {"institutions": {}, "operator": None, "oversight": None}
    until = (datetime.now(timezone.utc) + timedelta(days=365)).strftime("%Y-%m-%d")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db.tx() as conn:
        for code, title, ref, ops, prov in PURPOSES:
            instrument, provision = LEGAL[code]
            conn.execute("INSERT OR IGNORE INTO purposes(code,version,title,legal_ref,operations,provisional_allowed,status,"
                         "legal_instrument,legal_provision,effective_from,effective_to) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (code, 1, title, ref, json.dumps(ops), prov, "active", instrument, provision, "2026-01-01", None))
        for rc, trig, disp, hold, days in RETENTION:
            conn.execute("INSERT OR IGNORE INTO retention_schedule VALUES(?,?,?,?,?,?,?,?)",
                         (rc, 1, trig, disp, hold, days, "Draft schedule, instrument to be named by the legal basis", "draft"))
        for iid, name, sector, ops, purposes in INSTITUTIONS:
            conn.execute("INSERT OR IGNORE INTO institutions VALUES(?,?,?,?,?,?,?,?)",
                         (iid, name, sector, "active", json.dumps(ops), json.dumps(purposes), until, now))
            kid, secret = auth.create_principal(conn, "institution", iid, kid="ins_" + iid.lower().replace("-", ""))
            creds["institutions"][iid] = {"name": name, "kid": kid, "secret": secret,
                                          "token_key": secrets.token_hex(16), "purposes": purposes}
        kid, secret = auth.create_principal(conn, "operator", None, kid="op_01")
        creds["operator"] = {"kid": kid, "secret": secret, "label": "Accountable Officer"}
        kid2, secret2 = auth.create_principal(conn, "operator", None, kid="op_02")
        creds["operator2"] = {"kid": kid2, "secret": secret2, "label": "Second Reviewer"}
        kid, secret = auth.create_principal(conn, "oversight", None, kid="ovs_01")
        creds["oversight"] = {"kid": kid, "secret": secret, "label": "Independent Oversight"}
        ev = reg.audit.append(conn, "seed", "system.seeded", "", {"purposes": len(PURPOSES), "institutions": len(INSTITUTIONS)})
    reg.mirror.deliver([ev])
    os.makedirs(config.DATA_DIR, exist_ok=True)
    with open(config.DEMO_CREDS_PATH, "w") as f:
        json.dump(creds, f, indent=2)

    # synthetic population: invented references, tokenised the way an institution would
    def P(iid):
        c = creds["institutions"][iid]
        return {"kid": c["kid"], "role": "institution", "institution_id": iid}, c["token_key"]
    moh, moh_key = P("MOH-001")
    msp, msp_key = P("MSP-001")
    moe, moe_key = P("MOE-001")
    ATT = {"method": "local_register_search", "completed_at": now[:10], "procedure_ref": "SYN-SOP-01"}
    issued = []
    for n in range(synthetic):
        r = reg.assign(moh, {"purpose": "health_record_matching", "token": tokenise(moh_key, "SYN-MOH-%05d" % n, "health_record_matching"),
                                  "local_duplicate_check_completed": ATT})
        issued.append(r["uci"])
    for n in range(0, synthetic, 3):   # some people also known to Social Protection
        reg.link(msp, {"purpose": "social_protection_matching", "token": tokenise(msp_key, "SYN-MSP-%05d" % n, "social_protection_matching"), "uci": issued[n], "association_basis": "document_checked"})
    for n in range(synthetic // 2, synthetic // 2 + 12):
        reg.assign(moe, {"purpose": "education_duplicate_check", "token": tokenise(moe_key, "SYN-MOE-%05d" % n, "education_duplicate_check"),
                         "local_duplicate_check_completed": ATT})
    opr = {"kid": "op_01", "role": "operator", "institution_id": None}
    reg.set_status(opr, issued[5], "under_review", "synthetic example")
    reg.open_case(moh, {"uci": issued[7], "kind": "dispute", "detail": "Synthetic example: holder disputes a linked reference"})
    reg.open_case(moh, {"uci": issued[9], "kind": "correction", "detail": "Synthetic example: correction request"})
    reg.audit.anchor()
    return creds


if __name__ == "__main__":
    c = seed(reset=True)
    print("Seeded. Demo credentials written to", config.DEMO_CREDS_PATH)
