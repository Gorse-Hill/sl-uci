import json
import os

from flask import Flask, jsonify, request, send_from_directory

from . import auth, config, db
from .service import Registry, SluciError

STATIC = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
INST, OP, OVS = ("institution",), ("operator",), ("oversight",)


def create_app():
    app = Flask(__name__, static_folder=None)
    reg = Registry()
    app.registry = reg

    def body_json():
        if not request.get_data():
            return {}
        try:
            return json.loads(request.get_data())
        except ValueError:
            raise SluciError("BAD_JSON", "Request body is not valid JSON", 400)

    @app.errorhandler(SluciError)
    def on_error(e):
        if e.code == "RATE_LIMITED":
            try:
                with db.tx() as conn:
                    conn.execute("INSERT INTO requests(ts,institution_id,operation,purpose,result,uci) VALUES(?,?,?,?,?,?)",
                                 (auth.now_iso(), None, "gateway", None, "rate_limited", None))
            except Exception:
                pass
        return jsonify(error={"code": e.code, "message": e.message}), e.http

    @app.errorhandler(404)
    def nf(_):
        return jsonify(error={"code": "NOT_FOUND", "message": "No such endpoint"}), 404

    @app.errorhandler(405)
    def na(_):
        return jsonify(error={"code": "METHOD_NOT_ALLOWED", "message": "Method not allowed"}), 405

    # ---------------------------------------------------------------- public
    @app.get("/api/v1/health")
    def health():
        return jsonify(status="ok", version=config.VERSION, profile_active="v1.0")

    @app.get("/api/v1/audit/public-key")
    def pubkey():
        return jsonify(algorithm="Ed25519", public_key=reg.signer.public_hex)

    @app.get("/api/v1/demo/credentials")
    def demo_creds():
        if not config.DEMO_MODE or not os.path.exists(config.DEMO_CREDS_PATH):
            raise SluciError("NOT_FOUND", "Demo credentials are not exposed", 404)
        with open(config.DEMO_CREDS_PATH) as f:
            return jsonify(json.load(f))

    # ------------------------------------------------------------ institutions
    @app.post("/api/v1/assign")
    def assign():
        p = auth.authenticate(request, INST)
        return jsonify(reg.assign(p, body_json(), request.headers.get("Idempotency-Key")))

    @app.post("/api/v1/match")
    def match():
        p = auth.authenticate(request, INST)
        return jsonify(reg.match(p, body_json()))

    @app.post("/api/v1/link")
    def link():
        p = auth.authenticate(request, INST)
        return jsonify(reg.link(p, body_json()))

    @app.post("/api/v1/rekey")
    def rekey():
        p = auth.authenticate(request, INST)
        return jsonify(reg.rekey(p, body_json()))

    @app.get("/api/v1/notifications")
    def notifications():
        p = auth.authenticate(request, INST)
        return jsonify(reg.notifications(p))

    @app.post("/api/v1/validate")
    def validate():
        p = auth.authenticate(request, INST)
        return jsonify(reg.validate(p, body_json()))

    @app.post("/api/v1/cases")
    def cases_open():
        p = auth.authenticate(request, INST + OP)
        return jsonify(reg.open_case(p, body_json())), 201

    # ---------------------------------------------------------------- operator
    @app.get("/api/v1/admin/stats")
    def a_stats():
        auth.authenticate(request, OP)
        return jsonify(reg.stats())

    @app.get("/api/v1/admin/requests")
    def a_requests():
        auth.authenticate(request, OP)
        return jsonify(reg.recent_requests(min(int(request.args.get("limit", 10)), 200)))

    @app.get("/api/v1/admin/cases")
    def a_cases():
        auth.authenticate(request, OP)
        return jsonify(reg.cases(request.args.get("status")))

    @app.get("/api/v1/admin/institutions")
    def a_inst():
        auth.authenticate(request, OP)
        return jsonify(reg.institutions())

    @app.get("/api/v1/admin/purposes")
    def a_purposes():
        auth.authenticate(request, OP)
        return jsonify(reg.purposes())

    @app.get("/api/v1/admin/system")
    def a_system():
        auth.authenticate(request, OP)
        return jsonify(reg.system_status())

    @app.get("/api/v1/admin/audit")
    def a_audit():
        auth.authenticate(request, OP)
        return jsonify(reg.audit_events(int(request.args.get("after", 0)), min(int(request.args.get("limit", 50)), 500)))

    @app.get("/api/v1/admin/uci/<uci>")
    def a_uci(uci):
        p = auth.authenticate(request, OP)
        return jsonify(reg.view_record(p, uci))

    @app.post("/api/v1/admin/uci/<uci>/status")
    def a_status(uci):
        p = auth.authenticate(request, OP)
        b = body_json()
        return jsonify(reg.set_status(p, uci, b.get("status", ""), b.get("reason", "")))

    @app.post("/api/v1/admin/cases/<int:cid>/resolve")
    def a_resolve(cid):
        p = auth.authenticate(request, OP)
        b = body_json()
        return jsonify(reg.resolve_case(p, cid, b.get("action", ""), b.get("new_status"), b.get("note", ""), b.get("survivor"), b.get("override_reason", "")))

    @app.post("/api/v1/admin/cases/<int:cid>/rollback")
    def a_rollback(cid):
        p = auth.authenticate(request, OP)
        return jsonify(reg.rollback_merge(p, cid))

    @app.post("/api/v1/admin/institutions/<iid>/status")
    def a_inst_status(iid):
        p = auth.authenticate(request, OP)
        return jsonify(reg.set_institution_status(p, iid, body_json().get("status", "")))

    @app.post("/api/v1/admin/cases")
    def a_case_open():
        p = auth.authenticate(request, OP)
        r = reg.open_case(p, body_json())
        return jsonify(r), 201

    @app.post("/api/v1/admin/institutions/<iid>/exit")
    def a_inst_exit(iid):
        p = auth.authenticate(request, OP)
        return jsonify(reg.institution_exit(p, iid))

    @app.get("/api/v1/admin/linkages")
    def a_linkages():
        p = auth.authenticate(request, OP)
        reg.deny_enumeration(p, request.args.get("uci", "*"))

    # --------------------------------------------------------------- oversight
    @app.get("/api/v1/oversight/audit")
    def o_audit():
        auth.authenticate(request, OVS)
        return jsonify(reg.audit_events(int(request.args.get("after", 0)), min(int(request.args.get("limit", 200)), 1000)))

    @app.get("/api/v1/oversight/verify")
    def o_verify():
        auth.authenticate(request, OVS)
        return jsonify(reg.verify_audit())

    @app.post("/api/v1/oversight/anchor")
    def o_anchor():
        auth.authenticate(request, OVS)
        return jsonify(reg.audit.anchor() or {})

    # ------------------------------------------------------------------ static
    @app.get("/")
    def home():
        return send_from_directory(STATIC, "index.html")

    @app.get("/lookup")
    def lookup():
        return send_from_directory(STATIC, "lookup.html")

    @app.get("/static/<path:name>")
    def static_files(name):
        return send_from_directory(STATIC, name)

    return app
