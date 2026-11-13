# Pipeline requirements by stage (draft)

Measurable requirements for the SDLC pipeline, from an uploaded URS to a running app, grouped by the stage that has to
meet them. Sponsor priorities are proposals (Must / Should / Could) for the sponsor to confirm.

- **Method origin**: what produces the measurement. That is an evaluator check (`evals/`, check ids as in its README),
  a workspace record (questions, jobs, the factory run report), or a check this document proposes that doesn't exist yet.
- **Verification method**: Test (an automated run with a pass/fail result), Analysis (a figure computed from recorded
  data), Inspection (a person or script reading an artifact) or Demonstration (showing it working).

Baselines are from the runs on Oct 23–29: the Scoops reviews URS, the five sample URSs (taskboard, gather, ledger,
recipe-box, roomly) and LabLoan, scored with the tightened rubrics.

## 1. URS intake

| No. | Requirement | Sponsor priority | Pass definition | Method origin | Verification method |
|---|---|---|---|---|---|
| 1.1 | The uploaded URS is imported as written: every UR and NFR keeps its own ID and text. | Must | 100% of UR/NFR IDs and texts in the source appear unchanged in the workspace URS, for every sample URS. | URS importer (`urs_import.parse`) compared against the source document | Test |
| 1.2 | DOCX, PDF and Markdown URSs import. | Should | Each format imports with 0 requirements lost and the cover metadata (system name, version, author) filled. | Importer tests over one sample per format | Test |
| 1.3 | No model rewrites the URS. | Must | The approved URS revision is byte-identical to the import; no job writes to it. | Workspace revisions table; code inspection of the write paths | Inspection |

## 2. Grill-down

| No. | Requirement | Sponsor priority | Pass definition | Method origin | Verification method |
|---|---|---|---|---|---|
| 2.1 | One grill-down pass asks only the questions that change what gets built, each answerable with a click. | Must | ≤ 12 questions per pass; ≥ 90% have 2–4 options and exactly one recommended answer. | Workspace questions table (`origin = grill`) | Analysis |
| 2.2 | Human effort stays bounded across grill-down, spec and interface questions. | Should | ≤ 15 questions answered per 10 URS requirements. Baseline: Scoops 16 for 11, LabLoan 10 for 24. | Workspace questions table, all origins | Analysis |
| 2.3 | Every answer binds what comes after it. | Must | 0 spec items state what an answered question or a binding decision ruled out. Baseline (Nov 13): 0 on Test1 (18 bindings checked) and Test1016 (15); Test1's register has 2 conflicting escalation-limit decisions never marked superseded. | Evaluator Q5 (`evals/questions_check.py`, `evals/bindings.py`) | Test |

## 3. Functional spec

| No. | Requirement | Sponsor priority | Pass definition | Method origin | Verification method |
|---|---|---|---|---|---|
| 3.1 | Every UR and NFR is traced to the spec. | Must | 100% of URS requirements cited by at least one FR. Baseline: 100% on all samples. | Evaluator A1 | Test |
| 3.2 | What each requirement demands is stated as a rule, in testable acceptance criteria. | Must | ≥ 95% of rubric facets stated in one sentence (most in the criteria); 0 contradictions. Baseline: 0.92–1.00. | Evaluator A2 with the rubric's facets and contradictions | Test |
| 3.3 | The spec is well formed. | Must | All gates pass: IDs resolve, every FR has Given/When/Then criteria and a verification method, no item traces most of the URS, dependencies resolve without cycles. Baseline: ledger failed A8 (stale dependency ids; fixed Oct 29). | Evaluator gates A3–A6, A8 | Test |
| 3.4 | The spec adds nothing the URS rules out. | Must | 0 out-of-scope terms in spec items. | Evaluator A7 | Test |
| 3.5 | The rubric would notice a weak spec. | Must | All spec controls caught (numbers stripped, keywords only, criteria dropped). Baseline: 3/3 on every rubric. | Evaluator A2 controls | Test |
| 3.6 | Every number the URS states reaches the spec. | Must | 100% of the numbers a requirement writes in digits are stated in an item citing it. Baseline (Nov 13): 1.00 on the three Scoops fixtures; Test1016 0.82 (port 3000 and 127.0.0.1 dropped). | Evaluator A12 | Test |
| 3.7 | Each FR can be tested by someone who did not write it. | Should | ≥ 90% of FRs rated testable from their text alone by both of 2 reviewers; the proxy (Given/When/Then, no vague words) paired against them. Not measured yet. | Human criterion H2 (`evals/human.py`) | Inspection |

## 4. Interface (UI agent)

| No. | Requirement | Sponsor priority | Pass definition | Method origin | Verification method |
|---|---|---|---|---|---|
| 4.1 | Every FR a user acts on appears on a screen. | Must | 100% of user-facing FRs are served by a screen. | Evaluator A9 | Test |
| 4.2 | Each screen is specified well enough to build without guessing. | Should | 100% of screens have a layout region, an empty state, an error state and feedback after each action. | Evaluator gate A10 | Test |
| 4.3 | The built app follows the screens. | Should | One page per spec screen; 100% of feature modules mount on a spec screen. Baseline: 100% on the taskboard, ledger and recipe-box rebuilds. | Evaluator gate B8 | Test |
| 4.4 | A first-time user can do each screen's main task. | Should | ≥ 80% of screens rated 4 or 5 of 5 by both of 2 reviewers; the proxy (A10 per screen, every button mapped) paired against them. Not measured yet. | Human criterion H3 (`evals/human.py`) | Inspection |

## 5. Build (code factory)

| No. | Requirement | Sponsor priority | Pass definition | Method origin | Verification method |
|---|---|---|---|---|---|
| 5.1 | A build finishes unattended. | Must | 100% of planned tasks merged with 0 manual code fixes, in ≥ 90% of builds. Baseline: 4/4 rebuilds since the concurrency and sleep fixes; earlier recipe-box 2/3 and ledger interrupted. | Factory run report; workspace jobs | Analysis |
| 5.2 | The build's own tests pass. | Must | 100% of its own tests pass. Baseline: 100% (41–205 tests per build). | Evaluator B1 | Test |
| 5.3 | Every test-verified FR has a test that names it. | Should | ≥ 90% of FRs cited by a test name. Baseline: 0% on Oct 23, 100% since. | Evaluator gate B2 | Test |
| 5.4 | Every URS capability has an API route named for its resource. | Should | 100% of rubric capabilities have a route. Baseline: 100% (task-named routes until Oct 29). | Evaluator B4 | Test |
| 5.5 | The code adds nothing the URS rules out. | Must | 0 out-of-scope terms in source. | Evaluator B6 | Test |

## 6. Running app (acceptance)

| No. | Requirement | Sponsor priority | Pass definition | Method origin | Verification method |
|---|---|---|---|---|---|
| 6.1 | The running app does what the URS asks. | Must | ≥ 95% of the rubric's scenarios pass, and every Must UR has at least one passing scenario. Baseline: 6/6, 7/7, 6/6 on the rebuilds; Scoops 17/17. | Evaluator B7 (HTTP scenarios through an adapter) | Test |
| 6.2 | Refusals are enforced and explained. | Must | 100% of out-of-role, invalid and out-of-range requests refused with a 4xx and an error message. | Evaluator B7 refusal steps (`error_message`) | Test |
| 6.3 | Data survives a restart. | Must | The restart scenario passes. | Evaluator B7 restart step | Test |
| 6.4 | Pages respond within the URS's time budget. | Should | Each timed step within its budget (2 s in every sample URS). | Evaluator B7 `max_ms` steps | Test |
| 6.5 | The rubric would notice a faulty app. | Must | All probe controls caught (values blanked, refusals accepted, lists reversed where the URS orders them). Baseline: 100% after tightening. | Evaluator B7 controls | Test |

## 7. Across the pipeline

| No. | Requirement | Sponsor priority | Pass definition | Method origin | Verification method |
|---|---|---|---|---|---|
| 7.1 | The evaluation is deterministic. | Must | Two runs on the same inputs give identical reports apart from timings. | Evaluator run twice, reports compared | Test |
| 7.2 | Cost per requirement is bounded. | Should | ≤ 5 agent-minutes and ≤ 500k tokens per URS requirement. Baseline: 3.6 min and 420k (our flow), 6.1 min and 630k (Darren's format), Scoops Oct 23. | Factory run report and job usage | Analysis |
| 7.3 | Results are repeatable. | Could | Spec and code scores vary by ≤ 0.05 across 3 runs of the same URS. Not measured yet. | Evaluator over repeated runs | Analysis |
| 7.4 | Every result traces from URS to test. | Must | 100% of URS requirements trace to an FR, a screen or task, and a passing test or scenario. | Evaluator by-requirement table (A1, B2, B7) | Analysis |
| 7.5 | A build is demonstrable from the workspace. | Should | The built app starts in the live preview and a user completes each screen's main action. | Build page live preview; offline browser journey (`scripts/e2e-flow.mjs`); human criterion H4, paired with B7 (`evals/human.py`) | Demonstration |
