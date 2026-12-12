"""Shared API routes for both servers (server.py with FastAPI, dev_server.py with no installs)."""
import agent


def handle(method, path, query, body):
    """Return (status_code, json_dict)."""
    body = body or {}
    if path == "/api/health":
        return 200, {"ok": True, "ai": bool(agent.GEMINI_KEY), "model": agent.GEMINI_MODEL,
                     "rule_version": agent.RULES["rule_version"]}

    if path == "/api/explain" and method == "POST":
        return 200, agent.explain(body.get("scheme_id"), body.get("status"),
                                  body.get("met", []), body.get("unmet", []), body.get("lang", "en"))

    if path == "/api/ask" and method == "POST":
        out = agent.ask(body.get("question"), body.get("scheme_ids"), body.get("lang", "en"))
        flags = ["handover"] if out["handover"] else []
        case_id, case = agent.upsert_case(body.get("case_id"), "answered" if not out["handover"] else None, flags)
        out.update(case_id=case_id, case=case, question_id=body.get("question_id"))
        return 200, out

    if path == "/api/case" and method == "POST":
        case_id, case = agent.upsert_case(body.get("case_id"), body.get("step"), body.get("flags"),
                                          body.get("channel", "app"))
        return 200, {"case_id": case_id, "case": case}

    if path.startswith("/api/case/") and method == "DELETE":
        return 200, {"deleted": agent.delete_case(path.rsplit("/", 1)[-1])}

    if path == "/api/cases":
        return 200, {"cases": agent.list_cases()}

    if path == "/api/digilocker/mock":
        docs = [d for d in (query.get("docs") or "").split(",") if d]
        return 200, agent.digilocker_mock(docs)

    if path == "/api/ussd" and method == "POST":
        return 200, agent.ussd(body.get("session_id", "demo"), body.get("text", ""))

    return 404, {"error": "not found"}
