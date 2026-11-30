import os

DATA_DIR = os.environ.get("SLUCI_DATA", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data"))
DB_PATH = os.path.join(DATA_DIR, "registry.db")
AUDIT_MIRROR_PATH = os.path.join(DATA_DIR, "audit_mirror.db")
ANCHOR_PATH = os.path.join(DATA_DIR, "audit_anchors.jsonl")
SIGNING_KEY_PATH = os.path.join(DATA_DIR, "audit_signing.key")   # held by the signing service only
MASTER_KEY_PATH = os.path.join(DATA_DIR, "master.key")            # wraps principal secrets (KMS/HSM stand-in)
DEMO_CREDS_PATH = os.path.join(DATA_DIR, "demo_credentials.json")

DEMO_MODE = os.environ.get("SLUCI_DEMO", "1") == "1"
CLOCK_SKEW_SECONDS = int(os.environ.get("SLUCI_SKEW", "300"))
RATE_LIMIT_PER_MIN = int(os.environ.get("SLUCI_RATE", "120"))
DISPUTE_WINDOW_DAYS = 30
VERSION = "0.4.0-proto"

# Fields that must never reach the central service (raw local keys, sectoral payloads, personal attributes)
FORBIDDEN_FIELDS = {
    "local_ref", "local_key", "record_id", "national_id", "id_number", "name", "full_name", "first_name",
    "last_name", "dob", "date_of_birth", "birth_date", "phone", "mobile", "email", "address", "gender", "sex",
    "nationality", "clan", "biometric", "fingerprint", "photo", "diagnosis", "income", "case_file", "payload",
    "record", "attributes",
}

LIFECYCLE = {
    "provisional": {"active", "retired"},
    "active": {"under_review", "suspended", "retired"},
    "under_review": {"active", "suspended", "retired"},
    "suspended": {"active", "under_review", "retired"},
    "retired": set(),
}
