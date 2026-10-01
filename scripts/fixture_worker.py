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


def run_stage(payload):
    stage = payload["stage"]; urs = payload["urs"]
    requirement_ids = [r["id"] for r in urs["user_requirements"] + urs["non_functional_requirements"] if r.get("id")]
    trs = [t["id"] for t in payload["technical_requirements"]]
    first = requirement_ids[:1]

    def item(identifier, title, **extra):
        return {"id": identifier, "title": title, "description": extra.pop("description", title + "."), "requirement_ids": extra.pop("reqs", first),
                "technical_requirement_ids": extra.pop("trs", trs[:1]), "acceptance_criteria": "Given a submitted request, when it is processed, then the outcome is visible.",
                "expected_result": "Outcome recorded", "execution_status": "Not run", **extra}
    items = [item(f"{stage.upper()}-00{n}", f"{stage.title()} item for {tr or 'the URS'}", trs=[tr] if tr else []) for n, tr in enumerate(trs[:3] or [""], 1)]
    proposals = []
    if stage == "qa":
        items = [item(f"TC-{n:03d}", f"Verify {rid}", reqs=[rid], trs=[]) for n, rid in enumerate(requirement_ids, 1)]
    if stage == "code":
        items = [item("TASK-001", "Request routing service", write_scope=["backend/requests/"], checks=["pytest tests/test_routing.py"]),
                 item("TASK-002", "Routing API endpoint", depends_on=["TASK-001"], write_scope=["backend/api/routes.py"], checks=["pytest tests/test_routes.py"], trs=trs[1:2]),
                 item("TASK-003", "Status page view", write_scope=["frontend/status/"], checks=["npm test -- status"], trs=trs[2:3])]
    if stage in ("design", "backlog") and not any(d["key"] == "data.retention_period" for d in payload["decisions"]):
        proposals = [_decision("data.retention_period", "data", "How long are closed requests retained?", "7 years" if stage == "design" else "10 years", "property", impact="high",
                               rationale="Archiving and deletion depend on it.")]
    return {"draft": {"title": stage.title() + " draft", "summary": "Fictional parallel draft.", "sections": [{"term": "Approach", "acronym": "", "definition": "Derived from the frozen URS and technical specification."}],
                      "items": items, "assumptions": [], "open_issues": [], "diagram": ""},
            "proposed_decisions": proposals, "applied_decisions": [d["ref"] for d in payload["decisions"] if d["status"] == "decided"]}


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
