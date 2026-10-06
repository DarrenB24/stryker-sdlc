"""Deterministic worker used only by the browser regression journey and local demos.

FIXTURE_DELAY=<seconds> slows every fictional model call so parallel agent runs are visible in the UI;
SDLC_WORKER_CONCURRENCY sets the number of worker threads, as in the real worker.
"""
import copy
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


def fixture(kind, payload):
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
    if kind in {"stage", "chat_stage"}:
        # The single-stage "Generate with AI" button (outside a parallel run) expects the
        # draft itself back, not run_stage()'s {draft, proposed_decisions, applied_decisions}
        # wrapper - worker.py's store_artifact() for this kind validates `result` directly
        # as a StageDraft. Unwrap here rather than changing what run_stage() returns, since
        # the orchestrator's run path (kind="run_stage") still needs the wrapped shape.
        time.sleep(float(os.getenv("FIXTURE_DELAY", "0")))
        return run_stage(payload)["draft"]
    if kind == "grill":
        return grill(payload)
    if kind == "triage_change":
        return triage(payload)
    return {"findings": [], "questions": []}


# The grill-down design tree: each question lists the topics it depends on, so a round asks only the frontier.
GRILL_SCRIPT = [
    ("urs", "scope.release_boundary", [], "What is out of scope for the first release?", "Everything later depends on where the first release stops.",
     ["Reporting and analytics", "Mobile apps", "Nothing: build everything in the URS"], "Reporting and analytics"),
    ("urs", "users_roles.roles", [], "Which roles use the system?", "Stories and permissions are written per role.",
     ["Requester and approver", "Requester, approver and administrator"], "Requester, approver and administrator"),
    ("constraints", "architecture.tech_stack", [], "Which tech stack is the system built on?", "The architecture and every coding task depend on it.",
     ["TypeScript with Node.js and SQLite", "Python with FastAPI and PostgreSQL"], "TypeScript with Node.js and SQLite"),
    ("stories", "process.definition_of_done", ["users_roles.roles"], "When is a user story done?", "Acceptance criteria and the tests are written to this.",
     ["Acceptance criteria pass in an automated test", "A reviewer signs it off by hand"], "Acceptance criteria pass in an automated test"),
    ("constraints", "operations.hosting", ["architecture.tech_stack"], "Where is the system hosted?", "Deployment and the allowed services follow from it.",
     ["On-premises server", "Azure App Service"], "Azure App Service"),
    ("architecture", "architecture.components", ["architecture.tech_stack"], "How is the system split into components?", "Write scopes for parallel coding tasks follow the component boundaries.",
     ["One web app, API and UI modules", "Separate API and UI services"], "One web app, API and UI modules"),
    ("architecture", "integration.identity_provider", ["users_roles.roles"], "How do users sign in?", "Every role signs in, so the identity provider shapes the architecture.",
     ["Corporate SSO (SAML)", "Local accounts"], "Corporate SSO (SAML)"),
    ("stories", "process.error_paths", ["process.definition_of_done"], "Must every story cover its error path?", "Without it, failures are left to the coding agents to guess.",
     ["Yes, one error-path criterion each", "Only stories that change data"], "Yes, one error-path criterion each"),
]


def _constraints(answers, change=None):
    stack = answers.get("architecture.tech_stack", "TypeScript with Node.js and SQLite")
    hosting = answers.get("operations.hosting", "to be agreed")
    sso = answers.get("integration.identity_provider", "")
    lines = ["# Constraints & architecture", "", "## Tech stack", f"- {stack}", f"- Hosting: {hosting}", "", "## Constraints",
             "- Tests run with the language's built-in test runner.", "- No network access from tests."]
    if change:
        lines.append(f"- Change from the code: {change['proposed_change']}")
    lines += ["", "## Architecture", "```mermaid", "flowchart LR", '  user["User"] --> ui["Web UI"]', '  ui --> api["API module"]', '  api --> db[("Database")]']
    if sso:
        lines.append('  ui --> idp["Identity provider (SSO)"]')
    lines += ["```", "", "## Allowed dependencies", "- The standard library only.", "", "## Out of scope / forbidden",
              f"- {answers.get('scope.release_boundary', 'Nothing yet')}", ""]
    return "\n".join(lines)


def grill(payload):
    time.sleep(float(os.getenv("FIXTURE_DELAY", "0")))
    history = payload.get("grill_history", [])
    asked = {h["topic"] for h in history}
    answers = {h["topic"]: h["answer"] for h in history}
    status = {s["section"]: s["status"] for s in payload.get("sections", [])}
    focus = payload.get("focus_section")
    open_sections = {s for s, value in status.items() if value != "agreed"} if not focus else {focus}
    frontier = [q for q in GRILL_SCRIPT if q[0] in open_sections and q[1] not in asked and all(d in answers for d in q[2])]
    questions = [{"section": section, "topic": topic, "question": text, "rationale": rationale, "options": [_option(o) for o in options],
                  "recommended": recommended, "impact": "high" if section in ("constraints", "architecture") else "medium", "depends_on": deps}
                 for section, topic, deps, text, rationale, options, recommended in frontier]
    sections = []
    for section in ("urs", "stories", "constraints", "architecture"):
        mine = [f"- {h['question']} **{h['answer']}**" for h in history if h["section"] == section]
        if mine and status.get(section) != "agreed":
            remaining = [q for q in GRILL_SCRIPT if q[0] == section and q[1] not in asked]
            sections.append({"section": section, "summary": "\n".join(mine), "settled": not remaining})
    has_stack = any(t in answers for t in ("architecture.tech_stack", "operations.hosting", "architecture.components", "integration.identity_provider"))
    change = payload.get("change_request")
    return {"questions": questions, "sections": sections,
            "constraints_markdown": _constraints(answers, change) if has_stack or change else "",
            "done": not questions and not [q for q in GRILL_SCRIPT if q[0] in open_sections and q[1] not in asked]}


def triage(payload):
    detail = (payload["issue"]["title"] + " " + payload["issue"]["detail"]).lower()
    if any(word in detail for word in ("stack", "architecture", "database", "contradict", "dependency")):
        return {"classification": "contract_change", "reasoning": "The task needs something the agreed constraints rule out, so the contract has to change first.",
                "answer": "Wait for the updated constraints, then build on them.", "target_doc": "constraints", "target_ids": payload["issue"]["target_ids"],
                "proposed_change": "Allow the database the task needs and record it in the tech stack."}
    return {"classification": "inside_contract", "reasoning": "The contract leaves this implementation detail open.",
            "answer": "Keep the existing module layout and name the new file after the requirement it implements.", "target_doc": "code",
            "target_ids": payload["issue"]["target_ids"], "proposed_change": ""}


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
