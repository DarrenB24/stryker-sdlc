"""Deterministic worker used only by the browser regression journey and local demos.

FIXTURE_DELAY=<seconds> slows every fictional model call so parallel agent runs are visible in the UI;
SDLC_WORKER_CONCURRENCY sets the number of worker threads, as in the real worker.
"""
import copy
import re
from pathlib import Path
import json
import os
import threading
import time

from workspace import db, worker


def _answered_topics(payload):
    return {q["topic"] for q in payload.get("questions_and_answers", []) if q.get("status") != "open"}


def _req(description, criteria):
    return {"id": "", "description": description, "category": "", "measurable_criteria": "",
            "acceptance_criteria": criteria, "evidence_ids": [], "assumption": False}


def _domain_text(payload):
    """Everything that might name the application: the chat prompt (first draft), or the system name
    and purpose already on the URS (a later round, where there's no message - see worker.py's result_questions
    for how a round's own questions close once answered). Real Azure reads the prompt properly; this
    fixture only keys off a couple of phrases, so the demo shows domain-shaped output instead of the
    same canned text regardless of what you typed."""
    urs = payload.get("urs", {})
    return " ".join([payload.get("message", ""), urs.get("system_name", ""), urs.get("purpose_and_scope", "")]).lower()


def analyze_codebase(payload):
    """A codebase map and as-is requirements read off the file listing alone, citing real files, so the import journey
    and its tests run offline. A live model reads the code (ai.analyze_codebase)."""
    listing = payload.get("listing", [])
    profile = payload.get("profile") or {}
    features = [p for p in listing if p.startswith(("routes/", "src/routes/", "app/", "api/")) and "." in p.rsplit("/", 1)[-1]][:4]
    entry = next((p for p in listing if p.rsplit("/", 1)[-1] in {"server.js", "app.py", "main.py", "index.js", "main.go", "Program.cs"}), listing[0] if listing else "")
    requirements = [{"kind": "UR", "description": f"The system shall provide the {p.rsplit('/', 1)[-1].split('.')[0].replace('_', ' ')} feature implemented in {p}.",
                     "acceptance_criteria": f"Use the {p.rsplit('/', 1)[-1].split('.')[0]} feature in the running app and verify it responds.",
                     "category": "", "evidence": [{"path": p, "line": 1, "note": "feature entry"}]} for p in features]
    if entry:
        requirements.append({"kind": "UR", "description": "The system shall start as a web application that serves its pages to a browser.",
                             "acceptance_criteria": "Start the app with its start command and open it in a browser.", "category": "",
                             "evidence": [{"path": entry, "line": 1, "note": "entry point"}]})
    readme = next((p for p in listing if p.lower().startswith("readme")), "")
    tests = [p for p in listing if p.startswith("tests/")][:2]
    conventions = []
    if len(features) >= 2:
        conventions.append({"rule": "Each feature's API lives in its own file under routes/, exporting a default register(router, store) function.",
                            "evidence": [{"path": p, "line": 1, "note": "feature routes"} for p in features[:2]]})
    if len(tests) >= 2:
        conventions.append({"rule": "Tests use node:test with node:assert/strict, one file per feature under tests/.",
                            "evidence": [{"path": p, "line": 1, "note": "test file"} for p in tests]})
    return {"summary": f"A {profile.get('stack') or 'small'} application with {len(listing)} files.",
            "intent": f"{payload.get('system_name', 'The system')}: a small web app its developers extend one feature at a time.",
            "intent_evidence": [{"path": readme or entry, "line": 1, "note": "what the project says it is"}] if (readme or entry) else [],
            "architecture_evidence": [{"path": entry, "line": 1, "note": "server entry"}] if entry else [],
            "conventions": conventions, "unclear": ["Who are the app's users, and do any of them need to sign in?"],
            "purpose": f"{payload.get('system_name', 'The system')} as it exists today, imported for change.",
            "process": "Users open the app in a browser and use its features; the server stores what they enter.",
            "architecture": "A single server process serves the pages and the API.", "auth": "No sign-in was found.",
            "modules": [{"path": m, "purpose": "Application code"} for m in sorted({p.split("/")[0] for p in listing if "/" in p})[:6]],
            "entry_points": [{"path": entry, "description": "Starts the app"}] if entry else [],
            "interfaces": [{"kind": "http", "name": p, "location": p, "description": "Feature routes"} for p in features],
            "data_entities": [], "integrations": [],
            "risks": [] if any("test" in p for p in listing) else [{"title": "No tests", "location": "", "detail": "No test files were found."}],
            "requirements": requirements}


def app_name(request):
    """The new name a rename request gives: a quoted name, else what follows its last "to", "is", "as" or "called".
    "change the title of the project to Test-Demo" -> "Test-Demo"; "The App name is Shop Tester" -> "Shop Tester"."""
    quoted = re.search(r"[\"'“‘]([^\"'”’]{1,60})[\"'”’]", request)
    if quoted:
        return quoted.group(1).strip()
    parts = re.split(r"\s(?:to|is|as|called|into)\s", " " + request.strip() + " ", flags=re.I)
    name = parts[-1].strip().rstrip(".!") if len(parts) > 1 else ""
    return name if 0 < len(name) <= 60 else ""


def plan_change(payload):
    """A change planned offline: the files whose path or text share words with the request. Renaming the app finds
    where its name actually lives (the page title, the package name), as an agent reading the code would."""
    root = Path(payload["repo"])
    request = (payload.get("request", "") + " " + " ".join(a.get("answer", "") for a in payload.get("answers") or [])).lower()
    listing = payload.get("listing") or []
    def text(p):
        try:
            return (root / p).read_text(errors="ignore")
        except OSError:
            return ""
    answers = [a.get("answer", "").strip() for a in payload.get("answers") or [] if a.get("answer", "").strip()]
    # A rename is about the app's or project's name or title, not any sentence with "name" in it ("names the limit").
    renaming = re.search(r"\brename\b|\btitle\b|\b(app|project|site)(?:'s)?\s+(?:name|title)\b|\bname\s+(?:of\s+)?(?:the\s+)?(app|project|site)\b|\bcall\s+(?:it|the\s+app)\b", request)
    name = app_name(payload.get("request", "")) or (answers[-1] if renaming and answers else "")
    if renaming and not name:
        # Asking beats guessing: the plan names nothing until the developer says what the app is called.
        return {"summary": "Rename the app, once the new name is clear.", "approach": "", "files_to_change": [], "new_files": [],
                "acceptance_criteria": [], "contract_impact": [], "risks": [],
                "questions": [{"question": "What exactly should the app be called?", "options": [], "recommended": ""}]}
    if name and renaming:
        current = re.search(r"<title>([^<]*)</title>", text("public/index.html") or "")
        current = current.group(1).strip() if current else ""
        marks = ["<title>", "__APP_TITLE__", "__APP_SLUG__"] + ([current] if current else [])
        files = [p for p in listing if not p.startswith("tests/") and (p == "package.json" or any(m in text(p) for m in marks))][:8]
        return {"summary": f"Rename the app to {name}: the page title and brand the browser shows" + (", and the package name" if "package.json" in files else "") + ".",
                "approach": "Change the name where it is written; nothing reads it at runtime, so no code moves.",
                "files_to_change": [{"path": p, "why": "holds the app's name"} for p in files],
                "new_files": [{"path": "tests/app-name.test.js", "why": "checks the page shows the new name"}],
                "acceptance_criteria": [f"Given the app is running, when I open it, then the page title and header say {name}.",
                                        "Given the existing tests, when they run, then they all still pass."],
                "contract_impact": [{"clause": "The existing tests", "effect": "keeps", "note": "No behaviour changes."}],
                "risks": ["A test that checks the old name would need updating."], "questions": []}
    words = {w for w in re.findall(r"[a-z][a-z0-9]{3,}", request)} - {"should", "shall", "that", "with", "from", "when", "this", "into", "show"}
    hits = [p for p in listing if any(w in p.lower() for w in words)][:3]
    return {"summary": "Change " + (", ".join(hits) or "the code") + " to do what the request asks.", "approach": "",
            "files_to_change": [{"path": p, "why": "shares the request's words"} for p in hits], "new_files": [],
            "acceptance_criteria": ["Given the change, when the tests run, then they pass."] if hits else [],
            "contract_impact": [], "risks": [],
            "questions": [] if hits else [{"question": "Which part of the app should change?", "options": ["The pages", "The API"], "recommended": "The pages"}]}


def fixture(kind, payload):
    if kind == "analyze_codebase":
        return analyze_codebase(payload)
    if kind == "plan_change":
        return plan_change(payload)
    if kind in {"chat_urs", "draft"}:
        urs = copy.deepcopy(payload["urs"])
        text = _domain_text(payload)
        answered = _answered_topics(payload)
        if "ice cream" in text or ("review" in text and "shop" in text):
            urs["purpose_and_scope"] = (
                "A public site where people review ice cream shops: rate a shop, read other people's "
                "ratings, and find shops near them. Shop owners cannot edit or remove a review."
            )
            urs["basic_business_process_description"] = (
                "A visitor finds a shop, reads existing reviews, and submits their own rating and review. "
                "The shop's average rating updates immediately."
            )
            urs["process_steps"] = ["Visitor searches for or browses to a shop", "Visitor reads existing reviews",
                                     "Visitor submits a rating and review", "The shop's average rating updates"]
            urs["user_requirements"] = [
                _req("The system shall let a visitor submit a star rating and written review for a shop.",
                     "Submit a review and verify it appears on the shop's page."),
                _req("The system shall display a shop's average rating computed from its reviews.",
                     "Add a review and verify the shop's displayed average updates."),
                _req("The system shall let a visitor search for shops by name or location.",
                     "Search for a known shop and verify it appears in the results."),
            ]
            questions = []
            if "review_content" not in answered:
                questions.append({"topic": "review_content", "question": "What must a review include?",
                                   "rationale": "Nothing supplied says whether a rating alone is enough or if text or photos are required too.",
                                   "options": [_option("A star rating only"), _option("A star rating and written text"),
                                               _option("A star rating, text, and photos")],
                                   "recommended": "A star rating and written text", "impact": "medium"})
            if "anonymous_reviews" not in answered:
                questions.append({"topic": "anonymous_reviews", "question": "Does posting a review require an account?",
                                   "rationale": "This changes whether sign-in and identity requirements belong in the spec at all.",
                                   "options": [_option("Yes, an account is required"), _option("No, anyone can post anonymously"),
                                               _option("An account is required only to edit or delete a review")],
                                   "recommended": "Yes, an account is required", "impact": "high"})
            if "shop_response" not in answered:
                questions.append({"topic": "shop_response", "question": "Can a shop owner respond to a review?",
                                   "rationale": "Affects whether shop-owner accounts and a reply feature are in scope.",
                                   "options": [_option("Yes, publicly under the review"), _option("Yes, privately to the reviewer only"),
                                               _option("No, shop owners cannot respond")],
                                   "recommended": "Yes, publicly under the review", "impact": "medium"})
            return {"urs": urs, "explanation": "Drafted from the stated idea: a public ice cream shop review site.",
                    "findings": [], "questions": questions}
        urs["purpose_and_scope"] = (
            "The fictional intake workspace routes submitted requests to operations reviewers "
            "and returns incomplete requests to the requester."
        )
        urs["basic_business_process_description"] = "A requester submits an intake form for review."
        urs["process_steps"] = ["Requester submits an intake form", "Operations reviews the submission"]
        urs["user_requirements"] = [_req(
            "The system shall route each submitted intake form to an operations reviewer.",
            "An operations reviewer can open the routed submission.")]
        # A sample closed-set follow-up (multiple choice + a recommended option, same shape the real
        # model is now asked for) - demonstrates the UI; answering it closes the topic for good, so the
        # loop visibly converges rather than asking the same thing forever.
        questions = []
        if "retention_period" not in answered:
            questions.append({
                "topic": "retention_period",
                "question": "How long should closed requests be retained?",
                "rationale": "Archiving and deletion depend on a retention period, and nothing supplied states one.",
                "options": [_option("1 year"), _option("7 years"), _option("10 years")],
                "recommended": "7 years",
                "impact": "medium",
            })
        return {"urs": urs, "explanation": "Prepared a traceable fictional first draft.", "findings": [], "questions": questions}
    if kind == "chat_edit":
        fixes = _fix_patches(payload)
        if fixes:
            return {"answer": "Prepared fixes for the issues the AI can resolve. Items marked 'Needs you' are still yours.",
                    "patches": fixes, "findings": [], "questions": []}
        return {
            "answer": "Prepared a focused wording change.",
            "patches": [{
                "op": "replace",
                "path": "/user_requirements/UR-001/description",
                "value_json": '"The system shall route each submitted intake form to an operations reviewer within 5 seconds."',
                "reason": "Make the routing behavior measurable.",
                "evidence_ids": [],
            }],
            "findings": [],
            "questions": [],
        }
    if kind == "chat":
        return {"answer": "UR-001 covers fictional request routing.", "citations": ["UR-001"]}
    if kind in {"analyst", "run_stage", "critic"}:
        time.sleep(float(os.getenv("FIXTURE_DELAY", "0")))
        return {"analyst": analyst, "run_stage": run_stage, "critic": critic}[kind](payload)
    if kind in {"grill", "functional_spec", "interface_spec", "build_tasks"}:
        time.sleep(float(os.getenv("FIXTURE_DELAY", "0")))
        return {"grill": grill, "functional_spec": functional_spec, "interface_spec": interface_spec, "build_tasks": build_tasks}[kind](payload)
    if kind in {"stage", "chat_stage"}:
        # The single-stage "Generate with AI" button (outside a parallel run) expects the
        # draft itself back, not run_stage()'s {draft, proposed_decisions, applied_decisions}
        # wrapper - worker.py's store_artifact() for this kind validates `result` directly
        # as a StageDraft. Unwrap here rather than changing what run_stage() returns, since
        # the orchestrator's run path (kind="run_stage") still needs the wrapped shape.
        time.sleep(float(os.getenv("FIXTURE_DELAY", "0")))
        return run_stage(payload)["draft"]
    return {"findings": [], "questions": []}


def _fix_patches(payload):
    """Patches for the AI-fixable open findings, as the real model is told to return when asked to fix issues."""
    message = payload.get("message", "").lower()
    if not any(word in message for word in ("fix", "acceptance criteria")):
        return []
    urs = payload["urs"]; patches = []
    open_targets = {(f["target"], f["message"]) for f in payload.get("open_findings", []) if f.get("fixable_by") == "ai"}
    for section in ("user_requirements", "non_functional_requirements"):
        for r in urs[section]:
            if r.get("id") and not r.get("acceptance_criteria", "").strip() and not r.get("measurable_criteria", "").strip():
                patches.append({"op": "replace", "path": f"/{section}/{r['id']}/acceptance_criteria",
                                "value_json": json.dumps("Demonstrate in a scripted test that " + r["description"][0].lower() + r["description"][1:].rstrip(".") + "."),
                                "reason": "Make the requirement verifiable.", "evidence_ids": []})
            if any(t == r.get("id") and "TBD" in m for t, m in open_targets):
                patches.append({"op": "replace", "path": f"/{section}/{r['id']}/description",
                                "value_json": json.dumps(r["description"].replace("TBD", "the agreed").replace("tbd", "the agreed")),
                                "reason": "Remove the placeholder.", "evidence_ids": []})
    if "fix" in message and any(t == "non_functional_requirements" for t, _ in open_targets):
        patches.append({"op": "add", "path": "/non_functional_requirements/-", "value_json": json.dumps({
            "id": "", "description": "The system shall respond to user actions promptly.", "category": "Performance",
            "measurable_criteria": "95% of page loads complete within 2 seconds.", "acceptance_criteria": "", "evidence_ids": [], "assumption": True}),
            "reason": "Capture a measurable non-functional requirement.", "evidence_ids": []})
    if "fix" in message and any(t == "purpose_and_scope" for t, _ in open_targets):
        patches.append({"op": "replace", "path": "/purpose_and_scope", "value_json": json.dumps("Describe what the system is for and what it excludes."),
                        "reason": "The purpose was missing.", "evidence_ids": []})
    return patches


def _tr(title, statement, parents, concern, rationale="", previous=None):
    return {"id": (previous or {}).get(title, ""), "title": title, "statement": statement, "parent_ids": parents, "concern": concern,
            "derived": not parents, "rationale": rationale, "verification_method": "test",
            "acceptance_criteria": "Observable in a scripted test with recorded evidence.", "decision_keys": []}


def _option(label):
    return {"label": label, "description": ""}


def _decision(key, concern, question, statement, kind="executive", **extra):
    return {"key": key, "concern": concern, "kind": kind, "question": question, "statement": statement,
            "options": [_option(o) for o in extra.get("options", [])], "rationale": extra.get("rationale", "Needed by the technical requirements."),
            "reversibility": extra.get("reversibility", "two_way"), "impact": extra.get("impact", "medium"), "gxp_impact": extra.get("gxp", False),
            "requirement_ids": extra.get("requirement_ids", []), "evidence_ids": []}


def analyst(payload):
    urs = payload["urs"]; role = payload["role"]
    urs_items = [r for r in urs["user_requirements"] if r.get("id")]
    nfrs = [r for r in urs["non_functional_requirements"] if r.get("id")]
    previous = {item["title"]: item["id"] for item in payload.get("previous", [])}
    refining = bool(previous)
    decisions, questions, trs = [], [], []
    # FOCUS (a refine started from a failing readiness gate) names lost steps; the owning analyst covers them.
    focus = [t["id"] for t in payload.get("focus", [])]
    if role == "functional":
        trs = [_tr(f"{r['id']} behaviour", f"When a user completes the action described in {r['id']}, the system shall persist the result and show it in the requester's status view.", [r["id"]], "process", previous=previous) for r in urs_items[:2] + [r for r in urs_items[2:] if r["id"] in focus]]
    elif role == "integration":
        trs = [_tr("Identity provider outage", "If the identity provider is unavailable, then the system shall reject sign-in attempts and display a service message.", [], "integration",
                   "Every role must sign in to use the user requirements, so sign-in failure needs defined behaviour.", previous)]
        if not refining:
            decisions = [_decision("integration.identity_provider", "integration", "Which identity provider authenticates users?", "Corporate identity provider over SAML",
                                   options=["Corporate identity provider over SAML", "Local accounts managed in the application"], reversibility="one_way", impact="high",
                                   rationale="Authentication is expensive to change after validation.")]
    elif role == "security_compliance":
        restricted = next((r for r in urs_items if "only" in r["description"].lower()), urs_items[0] if urs_items else None)
        if restricted:
            trs.append(_tr("Role-restricted actions", f"The system shall permit the restricted action in {restricted['id']} only for users holding the authorised role.", [restricted["id"]], "security", previous=previous))
        trs.append(_tr("Audit trail for record changes", "When a controlled record changes, the system shall record the user, time, previous value and new value in an append-only audit trail.", [], "audit_compliance",
                       "Requests are controlled records; data integrity (ALCOA+) requires an audit trail even though no user requirement states it.", previous))
        if refining and any(d["key"] == "security.session_timeout" and d["status"] == "decided" for d in payload.get("decisions", [])):
            timeout = next(d["statement"] for d in payload["decisions"] if d["key"] == "security.session_timeout")
            trs.append(_tr("Idle session timeout", f"When a session is idle for {timeout}, the system shall end it and require sign-in again.", [restricted["id"]] if restricted else [], "security",
                           "Shared terminals must not expose requests.", previous))
        if not refining:
            questions = [{"topic": "security.session_timeout", "question": "How long may an idle session stay signed in?", "rationale": "Operations staff share terminals, so idle sessions expose requests.",
                          "options": [_option("15 minutes"), _option("30 minutes"), _option("8 hours")], "recommended": "15 minutes", "impact": "high", "targets": [restricted["id"]] if restricted else []}]
    elif role == "quality_operations":
        for r in nfrs:
            trs.append(_tr(f"{r['id']} target", f"The system shall meet this measured target: {r['measurable_criteria'] or r['description']}", [r["id"]], "performance", previous=previous))
            if r["measurable_criteria"] and not refining:
                decisions.append(_decision(f"performance.{r['id'].lower().replace('-', '_')}_target", "performance", f"What is the target for {r['id']}?", r["measurable_criteria"], "property", requirement_ids=[r["id"]]))
    return {"summary": f"Fictional {payload['role_label']} analysis of URS requirements.", "technical_requirements": trs, "decisions": decisions, "questions": questions, "assumptions": []}


# Fictional, domain-shaped content so a demo reads like a project rather than placeholders.
COMPONENTS = {"process": "Request workflow service", "integration": "Identity provider adapter", "security": "Access control",
              "audit_compliance": "Audit trail store", "performance": "Status page performance", "data": "Request data store",
              "operations": "Monitoring and alerting"}
STAGE_SUMMARY = {
    "design": "A web application with a request API, a workflow service and a relational store; sign-in is delegated to the corporate identity provider.",
    "backlog": "Epics grouped by the components in the design; stories and tasks are generated beneath them.",
    "code": "Three tasks with disjoint write scopes so coding agents can run them in parallel.",
    "qa": "One test case per user and non-functional requirement. Nothing has been executed yet.",
    "documentation": "Functional and technical design summary for reviewers and maintainers.",
    "handoff": "Runbook and configuration checklist for the operations team."}
STAGE_SECTIONS = {
    "design": [("Architecture", "Browser UI -> Request API -> workflow service -> request database; access control checks every action and every change is written to an append-only audit trail.")],
    "code": [("Repository layout", "backend/requests/ holds routing logic, backend/api/ the HTTP endpoints, frontend/status/ the requester status page.")],
    "documentation": [("Intended behaviour", "Requesters submit requests and follow their status; operations managers assign and reassign approvers."),
                      ("Interfaces", "REST API behind corporate single sign-on (SAML).")],
    "handoff": [("Runbook", "Restart the API service, then confirm the status page loads within the agreed target."),
                ("Configuration checklist", "Identity provider metadata, session timeout, retention period, audit trail storage.")]}
DESIGN_DIAGRAM = """flowchart LR
  R[Requester] --> UI[Intake and status UI]
  M[Operations manager] --> UI
  UI --> API[Request API]
  API --> AC[Access control]
  AC --> IDP[Corporate identity provider]
  API --> WF[Request workflow service]
  WF --> DB[(Request database)]
  WF --> AUD[(Append-only audit trail)]"""


def _component(tr):
    return COMPONENTS.get(tr.get("concern", ""), "Request handling")


def run_stage(payload):
    stage = payload["stage"]; urs = payload["urs"]
    requirement_ids = [r["id"] for r in urs["user_requirements"] + urs["non_functional_requirements"] if r.get("id")]
    trs = [t["id"] for t in payload["technical_requirements"]]
    first = requirement_ids[:1]

    def item(identifier, title, **extra):
        return {"id": identifier, "title": title, "description": extra.pop("description", title + "."), "requirement_ids": extra.pop("reqs", first),
                "technical_requirement_ids": extra.pop("trs", trs[:1]), "acceptance_criteria": "Given a submitted request, when it is processed, then the outcome is visible.",
                "expected_result": "Outcome recorded", "execution_status": "Not run", **extra}
    tr_rows = payload["technical_requirements"][:4]
    items = [item(f"{stage.upper()}-00{n}", f"{_component(tr)} ({tr['id']})", trs=[tr["id"]], reqs=tr.get("requirement_ids") or first,
                  description=f"Delivers {tr['id']}: {tr['description']}") for n, tr in enumerate(tr_rows, 1)] or [item(f"{stage.upper()}-001", "Request handling", trs=[])]
    proposals = []
    if stage == "qa":
        items = [item(f"TC-{n:03d}", f"Verify {rid}", reqs=[rid], trs=[]) for n, rid in enumerate(requirement_ids, 1)]
    if stage == "backlog":
        # The planning canvas groups items by their EPIC:/US:/TASK: title prefix, as the real
        # prompt requires; the first generation creates epics only.
        items = [item(f"BL-{n:03d}", f"EPIC: {_component(tr)}", trs=[tr["id"]], reqs=tr.get("requirement_ids") or first,
                      description=f"Everything needed to deliver {tr['id']}: {tr['description']}") for n, tr in enumerate(tr_rows, 1)] or [item("BL-001", "EPIC: Request handling", trs=[])]
    if stage == "code":
        items = [item("TASK-001", "Request routing service", write_scope=["backend/requests/"], checks=["pytest backend/requests/tests"],
                      description="Create the Python package backend/requests/ with routing.py exposing route_request(request: dict, reviewers: list[str]) -> str, "
                                  "which returns the reviewer with the fewest open requests and raises ValueError when reviewers is empty."),
                 item("TASK-002", "Routing API endpoint", depends_on=["TASK-001"], write_scope=["backend/api/"], checks=["pytest backend/api/tests"], trs=trs[1:2],
                      description="Create backend/api/routes.py with a Flask blueprint named api exposing POST /api/requests that validates a JSON body "
                                  "{title, requester}, calls backend.requests.routing.route_request and returns 201 with {id, assigned_to}; a missing field returns 400."),
                 item("TASK-003", "Status page view", write_scope=["frontend/status/"], checks=["node --test frontend/status"], trs=trs[2:3],
                      description="Create frontend/status/index.html and status.js. status.js exports renderStatus(requests) returning an HTML list of each request's "
                                  "title and status, and the page fetches GET /api/requests and renders the result.")]
    if stage in ("design", "backlog") and not any(d["key"] == "data.retention_period" for d in payload["decisions"]):
        proposals = [_decision("data.retention_period", "data", "How long are closed requests retained?", "7 years" if stage == "design" else "10 years", "property", impact="high",
                               rationale="Archiving and deletion depend on it.")]
    sections = [{"term": term, "acronym": "", "definition": text} for term, text in STAGE_SECTIONS.get(stage, [("Approach", "Derived from the frozen URS and technical specification.")])]
    return {"draft": {"title": stage.title() + " draft", "summary": STAGE_SUMMARY.get(stage, "Fictional parallel draft."), "sections": sections,
                      "items": items, "assumptions": ["Fictional demonstration content."], "open_issues": [], "diagram": DESIGN_DIAGRAM if stage == "design" else ""},
            "proposed_decisions": proposals, "applied_decisions": [d["ref"] for d in payload["decisions"] if d["status"] == "decided"]}


# Guided flow (workspace/flow.py): grill-down rounds, user stories and the build plan.
GRILL_ROUNDS = [
    [("process.request_statuses", "Which statuses does a request move through?", "The status page, filters and every hand-off depend on this.",
      ["Submitted, assigned, approved or rejected", "Submitted, in review, done", "Custom statuses per team"], "Submitted, assigned, approved or rejected", "high"),
     ("data.request_fields", "What must a requester fill in to submit a request?", "Sets the form, validation and what approvers see.",
      ["Title, details and priority", "Title and details only", "Title, details, priority and due date"], "Title, details and priority", "medium"),
     ("users_roles.reassignment", "Who can assign or reassign the approver of a request?", "Decides which screens and checks the assignment feature needs.",
      ["Operations managers only", "Managers and the current approver", "Anyone"], "Operations managers only", "high")],
    [("process.rejection_reason", "Must an approver give a reason when rejecting a request?", "Changes the decision form and what the requester sees.",
      ["Yes, a reason is required", "Optional", "No reason is captured"], "Yes, a reason is required", "medium"),
     ("usability.status_search", "How do people find a request on the status page?", "Changes the list view and the API's query parameters.",
      ["Filter by status and search by title", "Newest first, no filters", "Filter by requester only"], "Filter by status and search by title", "low")],
]
# Round 2 is the frontier those answers unblock: each question's prerequisites in the design tree.
GRILL_DEPENDS = {"process.rejection_reason": ["process.request_statuses"], "usability.status_search": ["process.request_statuses", "data.request_fields"]}
STORY_ISSUE = "Should requesters be notified when their request is decided?"


def _answers(payload):
    return {q["topic"]: q.get("answer", "") for q in payload.get("questions_and_answers", []) if q.get("status") == "answered"}


def grill(payload):
    """One interview pass: every question not asked yet, up to the limit."""
    asked = {q["topic"] for q in payload.get("questions_and_answers", [])}
    pending = [q for batch in GRILL_ROUNDS for q in batch if q[0] not in asked][:payload.get("limit", 12)]
    questions = [{"topic": t, "question": q, "rationale": r, "options": [_option(o) for o in opts], "recommended": rec, "impact": impact,
                  "depends_on": GRILL_DEPENDS.get(t, [])} for t, q, r, opts, rec, impact in pending]
    return {"summary": "Clarifying workflow states, inputs and who may act." if questions else "Nothing left that would change the functional spec or code.",
            "questions": questions, "done": not questions}


def functional_spec(payload):
    urs = payload["urs"]
    ids = [r["id"] for r in urs["user_requirements"] + urs["non_functional_requirements"] if r.get("id")] or []
    pick = lambda n: ids[n % len(ids):n % len(ids) + 1] if ids else []
    answers = _answers(payload)
    fields = answers.get("data.request_fields", "Title, details and priority")
    who = answers.get("users_roles.reassignment", "Operations managers only")
    reason = answers.get("process.rejection_reason", "Yes, a reason is required")

    def item(sid, title, description, criteria, n):
        return {"id": sid, "title": title, "description": description, "requirement_ids": pick(n), "technical_requirement_ids": [],
                "acceptance_criteria": "\n".join(criteria), "expected_result": "", "execution_status": "Not run", "verification_method": "test"}
    items = [
        {**item("F1", "FEATURE: Submit and track requests", "Requesters submit requests and follow their status.", [], 0)},
        item("R1", "FR: Requesters submit a request", f"Required fields: {fields}.",
             ["Given the request form, when I submit a title, my name and a priority, then the request is listed as submitted",
              "Given a missing title or name, when I submit, then I see which field is missing and nothing is saved"], 0),
        item("R2", "FR: Requesters find a request and see its status",
             "The list shows newest first with a status filter and a title search.",
             ["Given several requests, when I filter by a status, then only requests with that status are shown",
              "Given a search term, when I search, then only requests whose title matches are shown"], 1),
        {**item("F2", "FEATURE: Assign approvers", "Operations managers route each request to an approver.", [], 1)},
        item("R3", "FR: Managers assign or reassign an approver",
             f"Who may assign: {who}. Reassignment is allowed until the request is decided.",
             ["Given an open request, when a manager picks an approver, then the request becomes assigned to them",
              "Given an assigned request, when a manager picks another approver, then it is reassigned and the history records it",
              "Given a decided request, when a manager tries to reassign it, then it is refused"], 1),
        {**item("F3", "FEATURE: Decide requests", "Approvers approve or reject what is assigned to them.", [], 2)},
        item("R4", "FR: Approvers approve or reject their assigned requests",
             f"Rejection reason: {reason}.",
             ["Given a request assigned to me, when I approve it, then its status becomes approved and it leaves my queue",
              "Given a request assigned to me, when I reject it without a reason, then I am asked for a reason",
              "Given a request assigned to someone else, when I try to decide it, then it is refused"], 2),
    ]
    asked = {q["question"] for q in payload.get("questions_and_answers", [])}
    return {"title": "Functional spec", "summary": "Three features: submitting and tracking requests, assigning approvers, and deciding requests. Each feature is built as one vertical slice.",
            "sections": [], "items": items, "assumptions": ["Fictional demonstration content."],
            "open_issues": [], "diagram": "", "terraform": "",
            "data_model": [{"name": "Request", "description": "One operations request.", "fields": [
                {"name": "title", "type": "string", "required": True}, {"name": "status", "type": "enum", "required": True,
                 "enum_values": ["submitted", "assigned", "approved", "rejected"]}]}],
            "operations": [{"name": "submitRequest", "kind": "command", "actor": "Requester", "description": "Create a request.",
                            "errors": [{"condition": "title missing", "response": "400 with the missing field"}]}],
            # The interface agent (interface_spec below) lays out the screens.
            "screens": [],
            # What the spec writer can't settle comes back to grill-down as a question with options (flow.store_functional_spec).
            "questions": [] if STORY_ISSUE in asked else [{"topic": "process.decision_notification", "question": STORY_ISSUE, "rationale": "",
                "options": [{"label": "Yes, by email", "description": "Requesters get an email when their request is approved or rejected."},
                            {"label": "No notification", "description": "Requesters check the status themselves."}],
                "recommended": "Yes, by email", "impact": "medium"}]}


def interface_spec(payload):
    """The interface agent: lays out the functional spec's screens (flow.store_interface)."""
    return {"summary": "Three screens, one per role: requesters submit and follow requests, managers assign approvers, approvers decide.",
            "screens": [
                {"id": "requests", "name": "Requests", "purpose": "Submit a request and follow its status.", "actor": "Requester",
                 "layout": ["Form: New request — Title (required), Your name (required) [Submit request]",
                            "Filter: Status — All, Submitted, Assigned, Approved, Rejected",
                            "Table: Requests — Title, Requester, Status badge, Approver"],
                 "actions": [{"label": "Submit request", "operation": "submitRequest"}],
                 "navigation": ["Assign approvers and My approvals are tabs beside this one"],
                 "states": ["Empty: No requests yet — submit the first one above", "Error: the missing field is named under the form"],
                 "serves": ["FR-001", "FR-002"]},
                {"id": "assignments", "name": "Assign approvers", "purpose": "Operations managers add approvers and assign one to each request.",
                 "actor": "Operations manager",
                 "layout": ["Form: Add approver — Name (required) [Add approver]", "Table: Requests — Title, Status, Approver picker"],
                 "actions": [{"label": "Add approver", "operation": "addApprover"}], "states": ["After assigning: the row shows assigned"], "serves": ["FR-003"]},
                {"id": "approvals", "name": "My approvals", "purpose": "The assigned approver decides each request waiting for them.",
                 "actor": "Approver",
                 "layout": ["Form: Who are you — Approver name (required)", "List: Waiting for your decision — Title, Requester [Approve] [Reject]"],
                 "actions": [{"label": "Approve"}, {"label": "Reject"}], "states": ["Empty: Nothing is waiting for your decision"], "serves": ["FR-004"]}],
            "requirements": [], "assumptions": ["The status filter defaults to All."], "questions": []}


def build_tasks(payload):
    # An imported codebase (payload existing_code): the journey imports a copy of the node-web scaffold, so the same
    # three slices change it in place.
    if not payload.get("scaffold") and not (payload.get("existing_code") or {}).get("files"):
        return run_stage({**payload, "stage": "code"})["draft"]
    urs = payload["urs"]
    ids = [r["id"] for r in urs["user_requirements"] + urs["non_functional_requirements"] if r.get("id")]
    specs = [
        ("TASK-001", "requests", "Submit and track requests",
         "Build the requests feature in routes/requests.js, public/features/requests.js and tests/requests.test.js. API: POST /api/requests {title, requester, priority low|medium|high, description} returns 201 with status submitted; GET /api/requests with status and q filters; GET /api/requests/:id. UI: a submit form with validation messages, and a filterable, searchable list with status badges and history."),
        ("TASK-002", "assignments", "Assign approvers",
         "Build the assignments feature in routes/assignments.js, public/features/assignments.js and tests/assignments.test.js. API: GET/POST /api/approvers and PUT /api/requests/:id/assignee {approver, manager}. UI: a table of open requests with an approver picker that assigns or reassigns in place, and a form to add approvers."),
        ("TASK-003", "approvals", "Decide requests",
         "Build the approvals feature in routes/approvals.js, public/features/approvals.js and tests/approvals.test.js. API: GET /api/approvals?approver= and POST /api/requests/:id/decision {approver, decision, reason}; a rejection needs a reason. UI: the approver's queue with approve and reject actions."),
    ]
    items = [{"id": tid, "title": title, "description": description, "requirement_ids": ids[n:n + 1], "technical_requirement_ids": [],
              "acceptance_criteria": "Given the feature is merged, when its tests run with node --test, then they pass and the tab works in the running app.",
              "expected_result": "", "execution_status": "Not run", "concern": "process",
              # Assigning acts on submitted requests, so that slice depends on the requests one: the factory builds it
              # at the same time, against the requests interface, and verifies it once requests has merged.
              "depends_on": ["TASK-001"] if feature == "assignments" else [],
              "write_scope": [f"routes/{feature}.js", f"public/features/{feature}.js", f"tests/{feature}.test.js"],
              "checks": [f"node --test tests/{feature}.test.js"]} for n, (tid, feature, title, description) in enumerate(specs)]
    return {"title": "Build plan", "summary": "Three feature slices on the node-web scaffold, built in parallel; assignments builds against the requests interface and is verified once requests merges.",
            "sections": [{"term": "Layout", "acronym": "", "definition": "One routes/, public/features/ and tests/ file per feature; shared scaffold files are untouched."}],
            "items": items, "assumptions": [], "open_issues": [], "diagram": "", "terraform": ""}


def backlog_layer(payload, draft, layer):
    """Fictional counterpart of ai.generate_backlog_layer, used by the API when SDLC_FIXTURE_AI is set:
    two user stories under each epic, or two tasks under each story, keeping edited items as they are."""
    def child(parent, prefix, n, title):
        return {**parent, "id": f"{parent['id']}-{prefix}{n}", "title": f"{prefix}: {title}",
                "description": title + ".", "derived": False, "rationale": ""}
    items = [i for i in draft["items"] if not i["title"].startswith("TASK:") and (layer != "stories" or i["title"].startswith("EPIC:"))]
    result = []
    for i in items:
        result.append(i)
        name = i["title"].split(":", 1)[-1].strip()
        if layer == "stories" and i["title"].startswith("EPIC:"):
            result += [child(i, "US", 1, f"As a requester, I want {name.lower()} so that my request moves forward"),
                       child(i, "US", 2, f"As an operations manager, I want to oversee {name.lower()}")]
        if layer != "stories" and i["title"].startswith("US:"):
            result += [child(i, "TASK", 1, f"Implement the service logic for: {name}"),
                       child(i, "TASK", 2, f"Add the API endpoint and tests for: {name}")]
    time.sleep(float(os.getenv("FIXTURE_DELAY", "0")))
    return {**draft, "items": result}


def critic(payload):
    requirements = payload["urs"]["user_requirements"]
    target = requirements[-1]["id"] if requirements else "UR-001"
    return {"findings": [{"target": target, "quote": "status", "problem": "The statuses a requester can see are not defined, so the status page could be built several ways.",
                          "severity": "high", "suggestion": "List each visible status.", "question": "Which request statuses must a requester see?", "topic": "process.visible_statuses",
                          "options": [_option("Submitted, assigned, decided"), _option("Every internal workflow state")], "recommended": "Submitted, assigned, decided"}]}


def main():
    db.init()

    # /api/health's worker_running check looks for this file touched in the last 15s - without it,
    # Settings always reports "Background worker: Not detected" even though this one is running fine.
    def heartbeat():
        while True:
            (db.data_dir() / "worker-heartbeat").touch()
            time.sleep(3)
    threading.Thread(target=heartbeat, daemon=True).start()

    def loop(index):
        while True:
            if not worker.process_one(fixture, f"fixture:{index}"):
                time.sleep(0.1)
    threads = [threading.Thread(target=loop, args=(i,), daemon=True) for i in range(max(1, int(os.getenv("SDLC_WORKER_CONCURRENCY", "3"))))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


if __name__ == "__main__":
    main()
