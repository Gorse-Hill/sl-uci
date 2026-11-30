# SL-UCI Controlled Prototype v0.4 (Phase 4, synthetic data)

Flask + SQLite prototype of the SL-UCI client-reference service from the AG TECH proposal AGT-SLUCI-PP-001.
It runs on synthetic data only. Everything below runs offline with Python 3.10+, Flask and `cryptography`.

## Run

```bash
python run.py --reset          # seeds synthetic data, starts on http://127.0.0.1:5000
```

- `/` operator dashboard (Dashboard, Requests, Cases, Audit, Reports)
- `/lookup` institutional lookup for phones (tokenises a local reference in the browser)
- Demo sign-in reads `data/demo_credentials.json`. Set `SLUCI_DEMO=0` to switch the demo endpoint off.

## Test and harness

```bash
python -m unittest discover -s tests -v          # 40 tests: 18 acceptance themes (section 9.1), 14 for the v0.4 decisions, 7 for the OpenAPI contract and 1 that runs the harness
python tools/verify_audit.py --pub $(curl -s localhost:5000/api/v1/audit/public-key | python -c "import sys,json;print(json.load(sys.stdin)['public_key'])")
```

```bash
python tools/dr/harness.py --out dr_out        # DR-01 to DR-15 on synthetic data, writes dr_results.json and the dataset CSV
docker build -t sl-uci . && docker run -p 8000:8000 -v sluci-data:/data sl-uci   # gunicorn, one worker with threads
```

Contract: `docs/openapi.yaml` (OpenAPI 3.1). Threat model and DPIA draft, decision record and the DR test report are in `docs/`.

## What is built

| Proposal area | Where |
|---|---|
| UCI assignment, profile versioning | `sluci/identifiers.py` (v1.0: 100-bit random + modulo-37 check symbol; v1.0-chk32 and v0.3 stay valid for validation only) |
| Assignment, lookup, link, validate | `sluci/service.py`, `sluci/api.py` |
| Service-boundary data minimisation | `check_body()` rejects raw local keys, personal attributes and sectoral payloads; tokens must look like `TK-<hex>` |
| Local tokenisation | `sluci/client.py` and `static/sluci.js` (HMAC token under a per-purpose key; raw reference never leaves the institution) |
| Purpose catalogue, accreditation | `policy` logic in `Registry.decide()`; purposes and institutions are seeded in `sluci/seed.py` |
| Lifecycle | provisional, active, under_review, suspended, retired with an approved transition map |
| Correction, dispute, duplicate cases | hold behaviour, merge with alias handling, rollback inside a 30 day window |
| Audit trust services | `sluci/audit.py`: events commit in the same transaction as the state change, hash chain, Ed25519 signatures from a separate signing service, second store, anchors |
| Independent oversight | separate role; read-only audit and verify endpoints; `tools/verify_audit.py` needs only the public key |
| API security | HMAC signed requests, timestamp window, nonce replay protection, per-key rate limit, idempotency keys |

## v0.4 changes (decision backlog P-01 to P-08)

| Item | Decision | Where |
|---|---|---|
| P-01 | ADR-01 weighted modulo-37 check symbol, 37-symbol final position | `identifiers.py`, test `TestP01CheckSymbol` |
| P-02 | ADR-02 `local_duplicate_check_completed` (method, completed_at, procedure_ref) on new issue, recorded in the audit event | `service.assign`, `TestP02` |
| P-03 | ADR-03 outside the caller's linkage validate gives `valid` plus `outcome` only; unknown, retired and suspended look alike | `service.validate`, `TestP03` |
| P-04 | ADR-04 per-purpose tokenising keys derived from the institution key and purpose code | `client.purpose_key`, `sluci.js`, `TestP04` |
| P-05 | ADR-05 effective-from/to and structured legal reference on purposes; retention schedule with a record class | `db.py`, `seed.py`, `TestP05` |
| P-06 | ADR-06 survivor rule (more active purpose linkages, then earlier issue, written reason for an override) and a second reviewer for higher-risk merges | `service.resolve_case`, `TestP06` |
| P-07, P-08 | ADR-07 and ADR-08 match responses carry `outcome` (match, unable_to_determine, no_match_within_coverage), `coverage`, `human_review` and `correction_route` | `service.match`, `TestP07P08` |

A second operator key (`op_02`) is seeded for the second review. Tokens made with v0.3.1 keys differ from v0.4 tokens because the key is now per purpose.

## API (all signed: X-Key-Id, X-Timestamp, X-Nonce, X-Signature)

Signature = HMAC-SHA256(secret, `METHOD \n path?query \n timestamp \n nonce \n sha256(body)`).

Institution: `POST /api/v1/assign|match|link|validate|cases`
Operator: `GET /api/v1/admin/stats|requests|cases|institutions|purposes|system|audit|uci/<uci>`,
`POST /api/v1/admin/uci/<uci>/status`, `/admin/cases/<id>/resolve|rollback`, `/admin/institutions/<id>/status`
Oversight: `GET /api/v1/oversight/audit|verify`, `POST /api/v1/oversight/anchor`
Public: `GET /api/v1/health`, `GET /api/v1/audit/public-key`

Example (see `sluci/client.py` for a signed client):

```json
POST /api/v1/match
{"purpose": "social_protection_matching", "token": "TK-8F4D2A..."}
```

## Research and development (matching, privacy, pilot calibration)

- `sluci/linkage.py`: institution-side candidate matcher (part-level keyed Bloom filters, rare-part evidence in bits, graded part scores, birth-decade salt with probing). The registry never imports it and holds no names.
- `tools/rnd/`: experiments 1 to 6 (`experiment.py`, `experiment3.py`, `frequency_attack.py`, `salting_cost.py`, `experiment6.py`); results in `docs/rnd/`.
- `tools/pilot/pilot_calibrate.py`: reads a consented, de-identified pilot sample and returns thresholds with 95% intervals. `make_stand_in.py` writes a synthetic rehearsal file.
- `assign` accepts `intake_evidence {name_part_count, birth_year_present}` and replies with an intake level and the fields to collect.
- Reports: `docs/SL-UCI_RnD_Report_v1.1.*` and `docs/SL-UCI_Pilot_Calibration_Protocol_v1.0.*`.
- Publish: `bash scripts/publish_to_github.sh` after `gh auth login`.

## Prototype boundaries (swap points for the production build)

- Principal secrets are wrapped with a local master key. Production design uses HSM/KMS (WP-06).
- SQLite stands in for the production database; the audit second store is a separate SQLite file.
- The Flask development server is for local use. Production uses a WSGI server behind the API gateway.
- Dashboard figures come from the live database. The seed creates about 70 synthetic UCIs.

- Added in v0.4 after the decision backlog: association basis on link, migration of validated linkages with notices on merge, self-approval block, institution exit export, rekey, and enumeration denial (all covered by `tools/dr/harness.py`).
