#!/usr/bin/env python3
"""Independent audit verifier. Needs only the public key, the primary and mirror stores and (optionally) the anchor file.
Usage: python tools/verify_audit.py --pub <hex> [--primary data/registry.db] [--mirror data/audit_mirror.db] [--anchors data/audit_anchors.jsonl]"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sluci.audit import verify

ap = argparse.ArgumentParser()
ap.add_argument("--pub", required=True)
ap.add_argument("--primary", default="data/registry.db")
ap.add_argument("--mirror", default="data/audit_mirror.db")
ap.add_argument("--anchors", default="data/audit_anchors.jsonl")
a = ap.parse_args()
rep = verify(a.primary, a.mirror, a.pub, a.anchors)
print(json.dumps(rep, indent=2))
sys.exit(0 if rep["ok"] else 1)
