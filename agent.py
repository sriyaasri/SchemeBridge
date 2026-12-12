"""Sahayak, the SchemeBridge agent.

Pure Python (standard library only) so it runs anywhere. Used by server.py (FastAPI)
and dev_server.py (no-install fallback).

What the agent does:
  * decides eligibility with the shared JSON rules (never with AI)
  * picks the next question when information is missing
  * uses Gemini ONLY to explain results and answer questions from the scheme data
  * flags low confidence and hands the case to a human (CSC / helpline)
  * keeps only a case ID + status on the server, never the user's profile
"""
import json
import os
import secrets
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
RULES = json.loads((ROOT / "rules" / "schemes.json").read_text(encoding="utf-8"))
SCHEMES = {s["id"]: s for s in RULES["schemes"]}

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()
NOT_IN_DATA = "NOT_IN_DATA"

# --------------------------------------------------------------------------- rules
OPS = {
    "eq": lambda a, b: a == b,
    "neq": lambda a, b: a != b,
    "gte": lambda a, b: float(a) >= b,
    "lte": lambda a, b: float(a) <= b,
    "in": lambda a, b: a in b,
}


def _missing(v):
    return v is None or v == ""


def evaluate_scheme(scheme, profile):
    met, unmet, missing = [], [], []
    for c in scheme["conditions"]:
        v = profile.get(c["field"])
        if _missing(v):
            missing.append(c)
        elif OPS[c["op"]](v, c["value"]):
            met.append(c)
        else:
            unmet.append(c)
    status = "not_eligible" if unmet else ("missing_info" if missing else "possibly_eligible")
    return {"id": scheme["id"], "status": status, "met": met, "unmet": unmet, "missing": missing}


def evaluate_all(profile):
    return {
        "rule_version": RULES["rule_version"],
        "last_verified": RULES["last_verified"],
        "results": [evaluate_scheme(s, profile) for s in RULES["schemes"]],
    }


def next_question(profile):
    counts = {}
    for s in RULES["schemes"]:
        r = evaluate_scheme(s, profile)
        if r["status"] == "not_eligible":
            continue
        for c in r["missing"]:
            counts[c["field"]] = counts.get(c["field"], 0) + 1
    best = None
    for f in RULES["fields"]:
        if counts.get(f) and (best is None or counts[f] > counts[best]):
            best = f
    return best


# --------------------------------------------------------------------------- Gemini
LANG_NAME = {"en": "English", "ta": "Tamil", "hi": "Hindi"}


def call_gemini(prompt, timeout=20):
    """Return Gemini's text, or None if the key is missing or the call fails."""
    if not GEMINI_KEY:
        return None
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 400},
    }).encode("utf-8")
    # Key goes in a header (works for both new auth keys and older standard keys, and keeps it out of URLs/logs).
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",
                                                          "x-goog-api-key": GEMINI_KEY})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (urllib.error.URLError, KeyError, IndexError, TimeoutError, json.JSONDecodeError) as e:
        print("Gemini call failed:", e)
        return None


def _scheme_facts(scheme_ids, lang):
    facts = []
    for sid in scheme_ids:
        s = SCHEMES.get(sid)
        if not s:
            continue
        facts.append({
            "name": s["name"]["en"],
            "level": s["level"],
            "benefit": s["benefit"]["en"],
            "conditions": [c["reason"]["en"] for c in s["conditions"]],
            "documents": [d["en"] for d in s["documents"]],
            "how_to_apply": s["apply"]["en"],
            "official_url": s["official_url"],
        })
    return facts


def explain(scheme_id, result_status, reasons_met, reasons_unmet, lang="en"):
    """Plain-language explanation of a rules-engine result. The rules already decided."""
    s = SCHEMES.get(scheme_id)
    if not s:
        return {"text": "", "source": "none"}
    prompt = (
        "You are Sahayak, a kind helper for people in rural Tamil Nadu with little schooling.\n"
        f"Explain this eligibility result in {LANG_NAME.get(lang, 'English')} in at most 4 short, simple sentences.\n"
        "The result was decided by official rules. Do NOT change it and do NOT promise approval; "
        "say 'possibly eligible' and that the department makes the final decision.\n"
        f"Scheme facts: {json.dumps(_scheme_facts([scheme_id], lang), ensure_ascii=False)}\n"
        f"Result: {result_status}\nConditions met: {reasons_met}\nConditions not met: {reasons_unmet}\n"
    )
    text = call_gemini(prompt)
    if text:
        return {"text": text, "source": "gemini"}
    # Deterministic fallback: still useful with no key or no network.
    if result_status == "possibly_eligible":
        t = f"You may be eligible for {s['name']['en']}: {s['benefit']['en']}. The department makes the final decision."
    elif result_status == "not_eligible":
        t = f"You do not seem to qualify for {s['name']['en']} because: " + "; ".join(reasons_unmet) + "."
    else:
        t = f"We need a little more information to check {s['name']['en']}."
    return {"text": t, "source": "rules"}


def ask(question, scheme_ids, lang="en"):
    """Answer a free question using ONLY the scheme data. Low confidence -> human handover."""
    q = (question or "").strip()
    if not q:
        return {"answer": "", "confidence": "low", "handover": True, "reason": "empty question"}
    facts = _scheme_facts(scheme_ids or list(SCHEMES), lang)
    prompt = (
        "You are Sahayak, a helper for government welfare schemes in Tamil Nadu.\n"
        "Answer ONLY from the scheme facts below. If the answer is not in the facts, reply with exactly "
        f"{NOT_IN_DATA} and nothing else. Never guess amounts, dates or rules.\n"
        f"Reply in {LANG_NAME.get(lang, 'English')}, in at most 4 short, simple sentences.\n"
        f"Scheme facts: {json.dumps(facts, ensure_ascii=False)}\n"
        f"Question: {q}\n"
    )
    text = call_gemini(prompt)
    if text is None:
        return {"answer": "", "confidence": "low", "handover": True,
                "reason": "AI not reachable; a helper will answer"}
    if NOT_IN_DATA in text:
        return {"answer": "", "confidence": "low", "handover": True,
                "reason": "answer not found in verified scheme data"}
    return {"answer": text, "confidence": "high", "handover": False, "reason": ""}


# --------------------------------------------------------------------------- cases
# The server keeps ONLY a random case ID and its status. No name, no profile.
CASES_FILE = ROOT / "data" / "cases.json"
STEPS = ["checked", "documents", "applied", "answered"]


def _load_cases():
    try:
        return json.loads(CASES_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_cases(cases):
    CASES_FILE.parent.mkdir(exist_ok=True)
    CASES_FILE.write_text(json.dumps(cases, indent=2), encoding="utf-8")


def upsert_case(case_id, step=None, flags=None, channel="app"):
    cases = _load_cases()
    if not case_id or case_id not in cases:
        case_id = case_id or "SB-" + secrets.token_hex(3).upper()
        cases[case_id] = {"step": "checked", "channel": channel, "flags": [], "updated": 0}
    c = cases[case_id]
    if step in STEPS:
        c["step"] = step
    for f in flags or []:
        if f not in c["flags"]:
            c["flags"].append(f)
    c["updated"] = int(time.time())
    _save_cases(cases)
    return case_id, c


def delete_case(case_id):
    cases = _load_cases()
    existed = cases.pop(case_id, None) is not None
    _save_cases(cases)
    return existed


def list_cases():
    return _load_cases()


# --------------------------------------------------------------------------- DigiLocker (MOCK)
# Round 1 demo only: synthetic documents, no real DigiLocker connection.
MOCK_LOCKER = {"aadhaar", "ration_card", "bank"}


def digilocker_mock(doc_ids):
    return {
        "mock": True,
        "note": "Synthetic demo data. Real DigiLocker integration is planned after partner approval.",
        "documents": {d: (d in MOCK_LOCKER) for d in doc_ids},
    }


# --------------------------------------------------------------------------- SMS / USSD (SIMULATED)
# Round 1 demo only: driven by an on-screen phone simulator, not a real telecom line.
USSD_SESSIONS = {}
CHOICES = {
    "gender": ["female", "male", "other"],
    "income_max": [120000, 250000, 500000, 99999999],
    "occupation": RULES["fields"]["occupation"]["options"],
}
CHOICE_LABELS = {
    "gender": ["Female", "Male", "Other"],
    "income_max": ["Up to 1.2 lakh", "1.2-2.5 lakh", "2.5-5 lakh", "Above 5 lakh"],
    "occupation": ["Farmer", "Daily wage", "Student", "Homemaker", "Govt job", "Private job",
                   "Self-employed", "No work", "Retired"],
}
MENU = "SchemeBridge Lite\n1 Find schemes\n2 Check eligibility\n3 Documents\n4 How to apply"


def _ussd_prompt(field):
    label = RULES["fields"][field]["label"]["en"]
    t = RULES["fields"][field]["type"]
    if t == "bool":
        return f"{label}\n1 Yes\n2 No"
    if field in CHOICE_LABELS:
        return label + "\n" + "\n".join(f"{i+1} {o}" for i, o in enumerate(CHOICE_LABELS[field]))
    return f"{label}\n(type a number)"


def _scheme_list():
    return "\n".join(f"{i+1} {s['name']['en']}" for i, s in enumerate(RULES["schemes"]))


def ussd(session_id, text):
    """One USSD step. Returns {reply, end}. Same rules as the app."""
    s = USSD_SESSIONS.setdefault(session_id, {"mode": None, "profile": {}, "asking": None})
    text = (text or "").strip()
    if text in ("", "0"):
        s.update(mode=None, profile={}, asking=None)
        return {"reply": MENU, "end": False}
    if s["mode"] is None:
        if text == "1":
            return {"reply": "Schemes:\n" + _scheme_list() + "\n0 Menu", "end": False}
        if text == "2":
            s["mode"] = "check"
            s["asking"] = next_question(s["profile"]) or "age"
            return {"reply": _ussd_prompt(s["asking"]), "end": False}
        if text in ("3", "4"):
            s["mode"] = "docs" if text == "3" else "apply"
            return {"reply": "Choose scheme:\n" + _scheme_list(), "end": False}
        return {"reply": "Invalid choice.\n" + MENU, "end": False}
    if s["mode"] in ("docs", "apply"):
        try:
            sch = RULES["schemes"][int(text) - 1]
        except (ValueError, IndexError):
            return {"reply": "Invalid choice.\nChoose scheme:\n" + _scheme_list(), "end": False}
        if s["mode"] == "docs":
            body = "Documents:\n" + "\n".join("- " + d["en"] for d in sch["documents"])
        else:
            body = sch["apply"]["en"]
        s["mode"] = None
        return {"reply": f"{sch['name']['en']}\n{body}\n0 Menu", "end": False}
    # eligibility check
    f = s["asking"]
    ftype = RULES["fields"][f]["type"]
    try:
        if ftype == "bool":
            if text not in ("1", "2"):
                raise ValueError
            s["profile"][f] = text == "1"
        elif f in CHOICES:
            s["profile"][f] = CHOICES[f][int(text) - 1]
        elif ftype == "number":
            s["profile"][f] = int(text)
        else:
            s["profile"][f] = text
    except (ValueError, IndexError):
        return {"reply": "Please try again.\n" + _ussd_prompt(f), "end": False}
    nq = next_question(s["profile"])
    if nq:
        s["asking"] = nq
        return {"reply": _ussd_prompt(nq), "end": False}
    res = evaluate_all(s["profile"])
    ok = [SCHEMES[r["id"]]["name"]["en"] for r in res["results"] if r["status"] == "possibly_eligible"]
    case_id, _ = upsert_case(None, "checked", channel="ussd")
    USSD_SESSIONS.pop(session_id, None)
    if ok:
        msg = "Possibly eligible:\n" + "\n".join("- " + n for n in ok)
    else:
        msg = "No matching scheme found in our list."
    msg += f"\nCase {case_id}. Final decision is by the department. Rules v{res['rule_version']}"
    return {"reply": msg, "end": True}
