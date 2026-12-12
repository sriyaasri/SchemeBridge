# SchemeBridge

**Team TRI DIAS · Code Relay 5.0 · AI for Bharat, sub-track 01**

## Demo video
▶️ [Watch the 3-minute demo](https://www.youtube.com/watch?v=Nrj9fk9u0bU)

SchemeBridge helps people in rural Tamil Nadu find government schemes they may be eligible for, in Tamil, Hindi or English. It asks one simple question at a time and reads each answer back. It explains every result with reasons and tells the person which documents to keep ready. It keeps working without internet. A feature-phone version, **SchemeBridge Lite**, uses the same rules over USSD.

Two principles run through the design:

1. **Rules decide, AI explains.** Eligibility comes from a versioned JSON rules file. The same rules run on the phone and on the server. AI (Gemini) only rewrites results in simple words and answers questions *from the scheme data*. If it is unsure, a human helper takes over.
2. **Privacy by default.** Answers stay on the phone. The server keeps only a random case number, its progress step and flags. "Delete my data" removes everything from the phone and the server.

## Run it

```bash
# Option A: no installs (Python 3.9+ standard library)
python dev_server.py                 # http://localhost:8000

# Option B: FastAPI
pip install -r requirements.txt
uvicorn server:app --port 8000
```

AI is optional. To turn it on, copy `.env.example` to `.env` and set `GEMINI_API_KEY`. Without a key, explanations use the rules and every free question goes to a human helper.

| Page | URL |
|---|---|
| Citizen app (PWA, installable) | `/` |
| SchemeBridge Lite USSD simulator | `/sms.html` |
| Helper dashboard (e-Sevai / CSC) | `/helper.html` |

## Tests

```bash
node --test tests/*.mjs                   # rules engine (6 tests)
python -m unittest discover tests         # agent, privacy, USSD (12 tests)
python tests/e2e.py                       # full journey in a browser, incl. offline (needs playwright)
```

## Project layout

```
rules/schemes.json      6 schemes, 12 fields, en/ta/hi text, rule_version
web/rules-engine.js     evaluateScheme / evaluateAll / nextQuestion (runs on the phone)
web/index.html, app.js  PWA: consent → questions → results → documents → ask → status
web/i18n.js             UI text in English, Tamil, Hindi
web/sw.js               offline cache for app shell + rules
web/sms.html            USSD phone simulator
web/helper.html         helper dashboard
agent.py                Sahayak agent: rules (Python port), Gemini, cases, mock DigiLocker, USSD
api.py                  shared API routes; server.py (FastAPI) and dev_server.py (stdlib) both use it
```

## What is real, simulated and planned

| | Status in this prototype |
|---|---|
| Rules engine (6 TN + central schemes), same rules on phone and server | **Real** |
| One question at a time, chosen to decide the most schemes; read-back of each answer | **Real** |
| Results with reasons met / not met, rule version and date | **Real** |
| English, Tamil, Hindi UI and scheme text | **Real** |
| Listen (text-to-speech) | **Real**, uses the phone's built-in voices (Tamil voice depends on the device) |
| Explain simply / Ask Sahayak with Gemini, grounded in scheme data | **Real** when `GEMINI_API_KEY` is set; rules fallback otherwise |
| Low-confidence → human handover, flag on helper dashboard | **Real** |
| Offline: app opens and checks eligibility with no network | **Real** (service worker) |
| Offline questions queued in IndexedDB, synced when back online | **Real** |
| Case number + status steps; server stores no profile | **Real** |
| Delete my data (phone + server) | **Real** |
| Document checklist | **Real** |
| DigiLocker document check | **Simulated** (synthetic data, clearly labelled "demo") |
| SMS / USSD channel | **Simulated** (on-screen phone; same rules and case store) |
| Real DigiLocker integration | Planned, needs partner approval |
| Real USSD / SMS gateway (telecom aggregator) | Planned |
| Voice input (speech-to-text in Tamil) | Planned |
| Helper answers sent back to the citizen's phone | Planned (dashboard shows flags only) |
| Applying on the person's behalf | Not planned; we guide, the department decides |

> Rules are simplified from public scheme pages for the demo. Amounts and criteria must be checked on the official portal before applying.

## 3-minute demo video script

**0:00–0:20 · Problem.** "Lakshmi is 52, a widow in Villupuram. She doesn't know which schemes she can get, and the forms are in English." Show the app's start screen.

**0:20–1:25 · One full journey (Tamil).**
1. Tap **தமிழ்**. Read the consent card: answers stay on the phone, rules decide, the department makes the final decision. Tap agree.
2. Answer questions: age 52 → read-back "You said 52" → **ஆம், சரி**. Show **🔊** on one question. Gender, income, work, head of family, widow, ration card…
3. Results: **3 possibly eligible** (KMUT, CMCHIS, Widow Pension). Point at the ✓ reasons and the rules version.
4. Tap **🔊 கேளுங்கள்** on Widow Pension. Then **Explain simply**: "AI explained, the rules decided."

**1:25–1:50 · Documents and status.** Documents tab → combined checklist → **Check DigiLocker (demo)** ticks Aadhaar, ration card, bank passbook (say "demo data"). **My documents are ready** → Status shows case number **SB-XXXXXX** and the steps.

**1:50–2:30 · Failure path.** Turn on **airplane mode**. Banner: "You are offline. Checking still works." Ask: "Where is the e-Sevai centre?" → it shows **Waiting to send** with a question ID. Pull to refresh: the app still opens and results still show. Turn airplane mode off → banner "Back online" → status changes to **Sent to helper**.

**2:30–2:50 · Human in the loop and feature phones.** Open `/helper.html`: the same case number with **⚑ needs human answer**, and no name or profile on the server. Open `/sms.html`: dial `*123#` → 3 → 5 → widow pension documents on a feature phone.

**2:50–3:00 · Close.** Status → **Delete my data** → back to the start. "Rules decide, AI explains, people stay in control."
