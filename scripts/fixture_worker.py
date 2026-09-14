"""Deterministic worker used only by the browser regression journey."""
import copy
import time

from workspace import db, worker


def fixture(kind, payload):
    if kind in {"chat_urs", "draft"}:
        urs = copy.deepcopy(payload["urs"])
        urs["purpose_and_scope"] = (
            "The fictional intake workspace routes submitted requests to operations reviewers "
            "and returns incomplete requests to the requester."
        )
        urs["basic_business_process_description"] = "A requester submits an intake form for review."
        urs["process_steps"] = ["Requester submits an intake form", "Operations reviews the submission"]
        urs["user_requirements"] = [{
            "id": "",
            "description": "The system shall route each submitted intake form to an operations reviewer.",
            "category": "",
            "measurable_criteria": "",
            "acceptance_criteria": "An operations reviewer can open the routed submission.",
            "evidence_ids": [],
            "assumption": False,
        }]
        return {"urs": urs, "explanation": "Prepared a traceable fictional first draft.", "findings": [], "questions": []}
    if kind == "chat_edit":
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
    return {"findings": [], "questions": []}


def main():
    db.init()
    while True:
        if not worker.process_one(fixture):
            time.sleep(0.1)


if __name__ == "__main__":
    main()
