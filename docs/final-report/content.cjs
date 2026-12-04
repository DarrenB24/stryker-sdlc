// Report content. Blocks: h1, h2, h3, p (with **bold**), bullets, numbered, table, fig, note, todo, pagebreak.
// {fig:id} and {tab:id} in text become "Figure N" / "Table N".
const D = require('./data.json');
const T = D.totals, R = D.rows;
const money = (v) => '$' + v.toLocaleString('en-US', { maximumFractionDigits: v < 10 ? 2 : 0, minimumFractionDigits: v < 10 ? 2 : 0 });
const pct = (p, n) => Math.round((100 * p) / n) + '%';

const B = [];
const h1 = (t) => B.push(['h1', t]);
const h2 = (t) => B.push(['h2', t]);
const h3 = (t) => B.push(['h3', t]);
const p = (t) => B.push(['p', t]);
const bullets = (items) => B.push(['bullets', items]);
const numbered = (items) => B.push(['numbered', items]);
const table = (o) => B.push(['table', o]);
const fig = (o) => B.push(['fig', o]);
const note = (t) => B.push(['note', t]);
const todo = (t) => B.push(['todo', t]);
const pagebreak = () => B.push(['pagebreak']);

// ---------------------------------------------------------------- Executive summary
h1('Executive summary');
p('Stryker asked whether several cooperating AI agents, organized as a production line, can turn a release of requirements into working, reviewed code, and whether that measurably beats one developer working with one agent. We built that line, which we call the Code Factory, inside a local workspace that takes a customer\'s User Requirements Specification (URS) through clarifying questions and a functional spec to a running, tested app with every requirement traced to a commit. We then measured it against single-agent baselines on 10 URSs.');
p('**The short answer:** the line works, but it does not pay for itself in throughput. What improves the result is the spec it writes, not the number of agents. Given the same spec, a single Claude Code session matches the parallel factory for about one-thirteenth of the model cost. The factory\'s value is control and evidence: per-requirement traceability, gates that block weakened tests, escalations that ask a person a question with a recommended answer, and a run report for every build.');
table({
  id: 'headline',
  caption: 'Headline results: the same 10 URSs (5 to 24 requirements, 134 black-box scenarios) built four ways and scored by the same evaluator.',
  cols: [2.25, 1.05, 1.0, 1.1, 1.1],
  head: ['Build type', 'Scenarios passed', 'Mean code score', 'Model cost, 10 builds', 'Cost per passed scenario'],
  rows: ['single', 'parallel', 'alone', 'with-spec'].map((t) => [T[t].label, `${T[t].pass} / 134`, T[t].mean.toFixed(2), money(T[t].cost), money(T[t].cost_per_pass)]),
  align: ['left', 'center', 'center', 'center', 'center'],
});
p('Five findings carry the report:');
numbered([
  `**The spec is where the gain comes from.** Claude Code alone passes ${T.alone.pass} of 134 scenarios; given our functional spec it passes ${T['with-spec'].pass}, for ${money(T['with-spec'].cost - T.alone.cost)} more in total. The spec stage scores 0.99 against the URS and traces every one of the 114 URS requirements.`,
  `**The parallel factory ties the best baseline.** It passes ${T.parallel.pass} scenarios to Claude Code + spec's ${T['with-spec'].pass}, with a mean code score of ${T.parallel.mean.toFixed(2)} to ${T['with-spec'].mean.toFixed(2)}, at ${(T.parallel.cost / T['with-spec'].cost).toFixed(1)} times the model cost and ${(T.parallel.min / T['with-spec'].min).toFixed(0)} times the agent time.`,
  `**URS size decides the outcome.** On the six small URSs (5 to 11 requirements) both spec-fed builds pass all 48 scenarios. On the four large ones (15 to 24) every approach except the one-agent pipeline lands at 56 or 57 of 86 (65 to 66%). Averaging across sizes hides both facts.`,
  `**More agents beat one agent inside our harness, but not Claude Code.** The parallel pipeline passes nearly twice as many scenarios as our one-agent pipeline (${T.parallel.pass} vs ${T.single.pass}). On two large URSs its single agent merged nothing because it hit our harness's 15-minute limit per agent call, so part of that gap is our harness, not the agent count.`,
  '**Most tasks need no person, but large builds need rescue.** Of 143 coding tasks across the ten parallel builds, 108 passed the checker on the first try, 16 after a retry, 12 needed a person and 7 were not merged. Escalations concentrate on the largest URS: LabLoan alone needed 6.',
]);
p('**Recommendation, with conditions (Section 10):** adopt the spec stage now as the front end for whatever coding agent engineers already use, with a person answering its questions. Use the parallel factory only where the traceability evidence is the point and the URS has about 11 requirements or fewer, and do not adopt it for speed or cost. Before any pilot on Stryker code, run it on a real Stryker repository through the existing import path, add a human-only baseline and repeat each build at least three times.');
table({
  id: 'subq',
  caption: 'The brief\'s six sub-questions, answered in one line each, with the section that gives the evidence.',
  cols: [1.25, 4.15, 1.1],
  head: ['Sub-question', 'Our answer', 'Evidence'],
  rows: [
    ['1. Intake', 'Keep the URS verbatim, ask up to 12 clarifying questions per pass with a recommended answer each, then write a traced functional spec and screens. Spec score 0.99; every requirement traced.', 'Sections 2.2, 5.1'],
    ['2. Orchestration', 'Vertical-slice tasks that own their files, contract-first dependencies, a merge queue that reruns the full suite, then an acceptance check that opens fix tasks. Beats one agent with the same plan; ties one Claude Code session with the spec.', 'Sections 2.3, 5.2'],
    ['3. Roles', 'Worth separating: spec writer, planner, implementer, blind test author, checker. We did not isolate each role\'s contribution; the one measured split (factory vs one session) shows specialization adds control, not quality.', 'Sections 2.4, 9'],
    ['4. Quality', 'Deterministic gates (full suite, weakened tests, placeholders, secrets, write scope) plus a checker; a person answers escalations. Gates alone are not enough: every build passed its own tests while missing up to 77 of 134 scenarios.', 'Sections 3, 5.4'],
    ['5. Productivity', 'Measured by black-box scenarios passed, delivered requirements, cost and agent-minutes. The factory is not more productive than Claude Code + spec; it costs about 13 times more per passed scenario.', 'Sections 4, 6'],
    ['6. Governance', 'Traceability and run reports are built in; isolation, cost caps and protected files exist. Proprietary use needs tenant-hosted models, single sign-on, audit retention, and a prompt-injection red team we have not run.', 'Sections 7, 8'],
  ],
});
pagebreak();

// ---------------------------------------------------------------- 1. Introduction
h1('1. What we were asked, and what we built');
h2('1.1 The question');
p('The brief asks how to build a coding factory of cooperating agents that turns a release of requirements into working, reviewed code, and whether it measurably improves engineering productivity at acceptable cost, quality and risk. It warns that perceived and measured AI speed-ups often diverge, and that a well-measured negative result counts as success. We took that seriously: every number in this report comes from an automated evaluator that uses fixed rules, run over the same inputs for every build type.');
h2('1.2 What exists in December');
bullets([
  '**A local workspace** (React and TypeScript front end, FastAPI back end in Python, SQLite per project) that imports a URS, asks clarifying questions, writes a functional spec and screen designs, and runs the build. It runs on a Claude login through the Claude Code CLI, or on Azure OpenAI.',
  '**The Code Factory** inside it: a planner, parallel coding agents in separate git worktrees, a blind test author, deterministic gates, checkers, a merge queue, an acceptance check and an escalation path to a person. It can also build with a single coding agent, which is our second orchestration pattern.',
  '**An evaluator** (about 3,600 lines) that scores the spec against the URS and the running app against 134 black-box scenarios written from the URSs alone, with planted-fault controls that check the rubrics themselves.',
  '**A benchmark set and dataset:** 10 URSs, the final batch of 40 builds (10 URSs, four build types), their reports, logs, run drivers and analysis scripts.',
  '**Traceability and run reports** for every build: TRACE.md and trace.csv from requirement to commit and tests, RUN-REPORT.md with attempts, agent calls, tokens and the cached share.',
]);
h2('1.3 Where we departed from the brief');
p('Three changes shape how to read the results. Each is deliberate, and each limits what the results can claim (Section 9).');
table({
  id: 'deviations',
  split: true, caption: 'The brief\'s input contract, scope and baselines compared with what we built and measured.',
  cols: [1.3, 2.35, 2.85],
  head: ['Topic', 'The brief', 'What we did, and why'],
  rows: [
    ['Input', 'A release of user stories, an application description and a Git repository.', 'A URS (numbered UR and NFR requirements), chosen constraint modules and a starter scaffold. The factory writes its own stories (the spec\'s functional requirements), which puts intake inside the measured system instead of hand-preparing it.'],
    ['Codebase', 'An existing repository of 50,000+ lines with its own build and tests.', 'New apps built from a small Node.js scaffold. An import path for existing codebases (git, folder or zip, with a test baseline) exists but was not benchmarked.'],
    ['Benchmark', 'Three releases of 6 to 12 stories.', '10 URSs of 5 to 24 requirements (114 in all) with 134 scenarios, frozen before the final batch.'],
    ['Baselines', 'A developer alone, a developer with one agent, and the factory.', 'Claude Code alone (one agent, no person) and Claude Code given our spec. No human-only baseline, and human minutes were not measured.'],
    ['Patterns', 'At least two orchestration patterns.', 'Two: a parallel orchestrator with workers, and a one-agent pipeline sharing the same planning, gates and checks.'],
  ],
});
h2('1.4 Prior work that shaped the design');
p('Role-based multi-agent coding systems such as MetaGPT and ChatDev pass documents between a product manager, an architect and engineers; we kept the idea of typed hand-offs but made each station\'s output a schema the next station validates. Repository-issue benchmarks such as SWE-bench made agent coding measurable, and their critics showed how weak tests and contamination inflate scores; that is why our scenarios are written from the URS alone and never see a build, and why controls check that the rubric can fail. A 2025 randomized study by METR found experienced developers were slower with AI tools while believing they were faster, which is why we report only measured outcomes. Brooks\'s observation that adding people to a project adds coordination cost frames our parallel-versus-single comparison, and the DORA and SPACE frameworks informed which delivery measures we kept and which we rejected (Section 4.4).');


// ---------------------------------------------------------------- 2. The factory
h1('2. The factory: intake, orchestration and roles');
p('This section answers sub-questions 1 to 3. {fig:flow} shows the path from URS to running app. The brief\'s six stations map onto it as follows: intake is the URS import, constraints, grill-down and spec stages; release planning, implementation, verification and integration happen inside the Code Factory; reporting is the trace and run report.');
fig({ id: 'flow', file: 'd-inner-c1-flow.png', w: 6.5, caption: 'The guided flow. Nothing waits on an approval click: a person steers by answering questions and editing in place, and a change upstream marks later stages out of date.' });
h2('2.1 Stations and what each hands the next');
table({
  id: 'stations',
  split: true, caption: 'Stations on the line. Every hand-off is structured data the next station validates, not prose.',
  cols: [1.25, 2.6, 2.65],
  head: ['Station', 'What it does', 'What it hands on'],
  rows: [
    ['URS import', 'Imports DOCX, PDF or Markdown. Every UR and NFR keeps its ID and text; no model rewrites the URS.', 'The URS as numbered requirements.'],
    ['Constraints', 'One Markdown module per slot (stack, frontend, data, auth, deployment and others); a set picks every slot.', 'The chosen modules. The benchmark used the Node.js web app set.'],
    ['Grill-down', 'Asks up to 12 questions per pass, each with 2 to 4 options and a recommended answer.', 'A decision register that binds every later agent.'],
    ['Functional spec and screens', 'Writes features and functional requirements (FRs) with Given/When/Then criteria traced to URS IDs, then screens with empty and error states.', 'The spec, committed read-only into the build repository.'],
    ['Planner', 'Splits the spec into vertical-slice tasks that each own a route, a screen module and a test file; fixes shared helpers first.', 'A task graph with file ownership and frozen interfaces.'],
    ['Implementer and test author', 'One coding agent per task in its own git worktree; a separate test author writes tests from the interface without seeing the code.', 'A candidate commit with its tests.'],
    ['Gates and checker', 'Deterministic gates, then a checker that decides whether the code or the test is wrong.', 'A verdict per acceptance criterion.'],
    ['Merge queue and acceptance', 'Merges one task at a time and reruns the full suite; then integration and acceptance checks drive the merged app against every criterion.', 'The integrated app, plus fix tasks for what fails.'],
    ['Reporting', 'Writes commit trailers, TRACE.md, trace.csv and RUN-REPORT.md.', 'The traceability matrix, escalation list and run report.'],
  ],
});
h2('2.2 Intake: turning a URS into something agents can build');
p('Real requirements are underspecified, and the brief calls out deciding when to guess and when to ask as a core problem. Our answer is the grill-down. It reads the URS, the constraints and earlier answers and asks only questions that change what gets built, in batches of up to 12, each answerable with one click on a recommended option. Every answer becomes a binding decision that the spec writer, the planner and every coding agent read, which is how agents working in parallel agree on things the URS never said. Writing the spec settles anything still open with its recommendation and records that it did so.');
p('The spec stage then holds itself to the URS. An item may cite only requirements that exist, must carry testable criteria, must not add anything the URS rules out, and must carry every number the URS states. A follow-up check adds any URS detail that no criterion states yet. Section 5.1 shows the result: a mean spec score of 0.99 across the ten URSs.');
p('**The risk sits in the defaults.** Accepting recommended answers unattended is the largest single risk we found. In an earlier ServiceDesk run, grill-down recommended self sign-up when the URS said administrators create accounts, so no staff user could ever exist, and a complete build scored 0 of 21 twice. We now make grill-down recommend the least added structure and trim unsourced rules, but a person answering the questions remains a condition of use.');
h2('2.3 Orchestration: two patterns');
p('**Parallel pipeline.** A central orchestrator with workers ({fig:planning}). Each task owns its files, so two agents never edit the same file. A dependent task starts as soon as the interface it needs is frozen in the other task\'s plan rather than when that task merges, and while it waits it gives its slot to a task that can run. The number of agents at once follows the plan\'s widest wave, up to 8. Merges go through a queue one at a time, each rerunning the whole suite, so a cross-task break is caught before it reaches the main line. After the last merge, an integration check and an acceptance check run the merged app against every acceptance criterion and queue fix tasks for what fails.');
p('**One-agent pipeline.** The same spec, planning, gates, checker and acceptance check, but one coding agent takes the whole plan as a single task. It isolates the effect of splitting the work while holding everything else constant.');
fig({ id: 'planning', file: 'd-inner-c3-planning.png', w: 6.5, caption: 'How the planner keeps parallel agents from colliding: file ownership, contract-first dependencies and shared helpers fixed before coding.' });
p('**Recovery** ({fig:recovery}). When a check fails, the checker decides whether the code or the test is wrong and the right agent repairs it in the same worktree, up to two rounds. The task then retries, up to three attempts, each starting from the saved code. After that, or after the same failure twice, it asks a person a question with a recommended answer. A merge that breaks the suite pauses merging and opens a fix task. A long agent call continues in a new session with a hand-off, a usage limit is waited out, and a stopped worker keeps each task\'s code.');
fig({ id: 'recovery', file: 'd-inner-c4-recovery.png', w: 6.5, caption: 'The recovery path: repair, retry from saved code, then a person. The answer keeps the code and can grant the task an extra file.' });
h2('2.4 Roles and their contracts');
table({
  id: 'roles',
  split: true, caption: 'Role catalog for the final batch. Inputs and outputs are JSON validated against schemas in the repository\'s schemas/ folder; tools are granted per role.',
  cols: [1.35, 0.8, 2.2, 2.15],
  head: ['Role', 'Model', 'Responsibility and tools', 'Observed failure modes'],
  rows: [
    ['Grill-down', 'Sonnet', 'Questions with options and a recommendation; no file or shell access.', 'A recommended default can contradict the URS (ServiceDesk sign-up).'],
    ['Spec writer and interface agent', 'Sonnet', 'FRs with criteria traced to URS IDs; screens with empty and error states.', 'States 93% of URS rules in one sentence; misses the rest (Section 5.1).'],
    ['Planner', 'Sonnet', 'Task graph, file ownership, frozen interfaces; read-only.', 'Gives a task another task\'s criterion, which no retry can fix.'],
    ['Implementer', 'Sonnet', 'Code in its own worktree; shell only through allowed commands in a sandbox with no network.', 'Seams between tasks disagree on large URSs; long calls hit time limits.'],
    ['Test author', 'Sonnet', 'Tests from the interface alone, without seeing the code.', 'Tests that pin markup or check the wrong rule (LabLoan password length).'],
    ['Per-task and integration checkers', 'Haiku', 'Verdict per criterion; decides whether code or test is wrong.', 'Fails criteria no code can meet (platform-enforced rules), now marked advisory.'],
    ['Acceptance checker', 'Sonnet', 'Drives the merged app against every criterion; opens fix tasks.', 'Expensive: 26% of the SterileTrack build\'s tokens; capped by a spend limit.'],
  ],
});
p('We did not isolate each role\'s contribution with ablation runs, so the brief\'s questions about whether a separate reviewer or a test-first author is measurably better remain open. The one controlled comparison we have is between whole configurations, reported in Section 5.');


// ---------------------------------------------------------------- 3. Quality
h1('3. Quality gates and the human in the loop');
p('This section answers sub-question 4. The factory treats passing tests as necessary but not sufficient: deterministic gates run before any agent judges the work ({tab:gates}), and the evaluator\'s own checks show why that matters.');
table({
  id: 'gates',
  caption: 'Merge gates in the factory. All are deterministic code, not model judgments; 20 unit tests built on seeded diffs check that they fire.',
  cols: [1.7, 3.3, 1.5],
  head: ['Gate', 'What it blocks', 'Status'],
  rows: [
    ['Full test suite', 'Any failing test, across every feature, on every merge.', 'In use'],
    ['Syntax', 'A changed file that does not parse.', 'In use'],
    ['Weakened tests', 'A deleted, skipped or weakened test, including another feature\'s; fewer assertions count.', 'In use; a person may approve a named rewrite'],
    ['Placeholders', 'An unimplemented function body. New TODO or FIXME notes are flagged for review but do not block.', 'In use'],
    ['Secrets', 'A committed credential or key.', 'In use'],
    ['Protected files', 'Any edit to the spec documents or agent instructions.', 'In use'],
    ['Write scope', 'A change outside the files the task owns.', 'In use'],
    ['Dependency manifests', 'A new or changed dependency, which is routed to a person.', 'In use'],
    ['Coverage and mutation score', 'A drop in coverage or mutation score.', 'Not implemented'],
  ],
});
fig({ id: 'guardrails', file: 'd-inner-c5-guardrails.png', w: 6.2, caption: 'Guardrails a test run cannot see: what the gates block, and how coding agents are isolated.' });
h2('3.1 Evidence that the checks catch defects');
p('The brief asks for seeded defects and a detection rate. We have two partial forms of that evidence. First, the factory gates have 20 unit tests built on seeded diffs (a weakened test, a placeholder, a committed secret and so on) that must fail them, alongside clean diffs that must pass. Second, the evaluator plants faults to test its own rubrics: it strips numbers from the spec, cuts items down to keywords, or drops criteria, and in the running app it blanks values, turns refusals into successes and reverses ordered lists. Every planted fault was caught on every rubric. We did not run the planned catalog of 20 to 30 seeded defects on real benchmark branches, so we cannot report a per-gate detection rate.');
p('**Own tests are not proof.** Every one of the 40 final builds passed 100% of its own tests (2,345 tests across the ten parallel builds), yet those same builds failed 29 of 134 black-box scenarios, and the one-agent builds failed 77. A factory that gates only on its own tests would have shipped all of them. That gap is the strongest argument in this report for independent acceptance tests written from the requirements.');
h2('3.2 Where a person stays in the loop');
bullets([
  '**Answering grill-down questions** before the spec is written. This is the highest-value human step (Section 2.2).',
  '**Answering escalations:** after three failed attempts or the same failure twice, a task asks a question with a recommended answer. 12 of 143 tasks did this in the final batch.',
  '**Approving dependency changes** and any rewrite of an existing test.',
  '**Reviewing large builds.** On URSs over about 11 requirements no build type passed more than two-thirds of the scenarios, so a person must review before acceptance.',
]);
p('In the benchmark batch, escalations were answered by a Claude prompt acting as the person, so the batch measures no real human minutes. Section 9 treats this as a confound.');
h2('3.3 Prompt injection and isolation');
p('We did not attack our own system, so prompt injection is mitigated but untested. The mitigations in place are structural: each coding agent runs in its own git worktree; shell commands run in Claude Code\'s sandbox with no network access and writes confined to that worktree; tools are granted per role, and anything not allowed is refused rather than prompted; the spec documents and agent instructions are protected files; and the workspace binds only to the local machine. A malicious URS or a poisoned comment could still steer an agent\'s code within its own task, which the gates and acceptance check would catch only if it broke a test or a scenario. A red team is the first item in the governance proposal.');


// ---------------------------------------------------------------- 4. Measurement
h1('4. How we measured');
p('This section answers the method half of sub-question 5.');
h2('4.1 Benchmark set');
table({
  id: 'urs',
  caption: 'The ten URSs, frozen before the final batch. Requirements count UR and NFR items; scenarios are black-box tests written from the URS alone.',
  cols: [1.15, 3.6, 0.7, 1.05],
  head: ['URS', 'What the app does', 'Req.', 'Scenarios'],
  rows: [
    ['Taskboard', 'A to-do list for one team: add tasks, see open and done, tick them off.'],
    ['Recipe Box', 'A household\'s recipes: add, find by an ingredient, rate the ones cooked.'],
    ['Gather', 'An organizer posts small events; people RSVP by name until full.'],
    ['Ledger', 'A personal expense tracker with totals and category filters.'],
    ['Roomly', 'Books meeting rooms by time slot so two meetings never share a room.'],
    ['Scoops', 'A review site for an ice cream shop\'s flavors, with member reviews and moderation.'],
    ['TrainTrack', 'A manufacturing site\'s training records: required courses per job and completions.'],
    ['ServiceDesk', 'Employees raise IT tickets; the IT team works them to resolution.'],
    ['SterileTrack', 'A hospital sterile processing department tracks instrument trays through cleaning and sterilization loads.'],
    ['LabLoan', 'A research site shares lab equipment: booking, hand-out, return, calibration and maintenance.'],
  ].map((r, i) => [...r, String(R[i].req), String(R[i].parallel.n)]),
  align: ['left', 'left', 'center', 'center'],
});
h2('4.2 Four build types');
bullets([
  '**One-agent pipeline:** our workspace and factory with one coding agent.',
  '**Parallel pipeline:** our workspace and factory with parallel coding agents, up to 8 at once.',
  '**Claude Code alone:** one Claude Code session given the URS, the same constraints and the same starter app, asked to build it.',
  '**Claude Code + our spec:** the same, but also given the functional spec and screens our pipeline wrote for that URS.',
]);
p('All four used the same model family (Sonnet through the Claude Code CLI, with checkers on Haiku in the pipelines), the same Node.js scaffold and the same evaluator. The pipelines ran unattended: a driver script answered escalations with a Claude prompt acting as the person. Each cell is one build.');
h2('4.3 The evaluator');
p('The evaluator scores in two parts using fixed rules only (regular expressions, set comparisons, test runs and HTTP checks), so the same output always gets the same score.');
bullets([
  '**Part A, URS to spec:** every requirement traced, each rule the URS demands stated in one sentence of the criteria, nothing out of scope, a screen for every user-facing FR, every number carried. Seven further gates check format and traceability.',
  '**Part B, spec to running app:** the build\'s own tests, an API route for every capability, no out-of-scope code, and the black-box scenarios. The app is started fresh on a free port with empty data, and each scenario runs as real HTTP requests with checks on stored values, order, counts, error messages, timing and restarts.',
  '**Code score** = (0.5 × own tests + routes + scope + 3 × scenarios) ÷ 5.5, multiplied by the square of the share of requirements delivered (all of a requirement\'s scenarios pass). A missing requirement therefore costs more than its share.',
  '**Adapters:** each build gets an adapter that maps the rubric\'s abstract calls to that build\'s routes. A model writes it from the build\'s code, but it may only use routes the build really registers and never sees the expected results.',
]);
h2('4.4 What we measured, and what we refused to');
p('Our primary outcome is **black-box scenarios passed**, because it is the only measure that checks behavior against the requirements without trusting the build. Secondary measures are delivered requirements, the code and spec scores, first-pass acceptance of tasks, escalations, model cost, tokens and agent-minutes (the summed duration of all agent calls). We report cost as the API-equivalent figure the Claude CLI prints, since the builds ran on a subscription that does not bill per token.');
p('We rejected lines of code, commit counts and pull requests opened, because the factory produces more of all three without producing more working behavior. We also rejected **own tests passing**, which Section 3.1 shows is uninformative: it was 100% for every build. Wall-clock time is reported only for the Claude Code baselines, because pipeline wall time was distorted by machine sleep, outages, usage-limit waits and resumed builds.');
h2('4.5 Protocol, and how it drifted');
p('The measurable requirements and their thresholds were written before the final batch (in evals/REQUIREMENTS.md), and the URSs and rubrics were frozen. Three things drifted, and we disclose each: fixes to the pipeline landed during the batch (the large parallel builds of SterileTrack and LabLoan ran on code with the Nov 20 recovery fixes); evaluator gaps found during the batch were fixed in code and every affected build was re-scored, across all four types; and several runs were invalidated by harness failures (an expired login, a driver race) and run again. RUNLOG.md marks every invalid run.');


// ---------------------------------------------------------------- 5. Results
h1('5. Results');
h2('5.1 The spec: URS to functional spec');
p('There is one spec per URS, shared by both pipelines and by Claude Code + our spec. The mean spec score is 0.99. Every one of the 114 URS requirements is traced to the spec, no out-of-scope term appears, every user-facing requirement has a screen, and all 80 numbers the URSs state are carried into an item. The one check that loses points is whether each rule a URS demands is stated in one sentence of the criteria: 399 of 427 (93%). Six of the ten specs pass all seven gates; the misses are one over-broad item on Roomly, one untraced item on SterileTrack, and the start-from-empty-data check on Scoops and TrainTrack.');
fig({ id: 'parta', file: 'd-scores-part-a.png', w: 6.5, caption: 'Part A, check by check, for each URS. One spec per URS; Claude Code alone writes none.' });
h2('5.2 The running app: scenarios passed');
p(`{fig:scenarios} is the central result. The parallel pipeline passes ${T.parallel.pass} of 134 scenarios and delivers 79 of 105 rubric requirements; Claude Code + our spec passes ${T['with-spec'].pass} and delivers 76; Claude Code alone passes ${T.alone.pass} and delivers 67; the one-agent pipeline passes ${T.single.pass} and delivers 44. The parallel pipeline passes every scenario on 6 URSs, as does Claude Code + spec.`);
fig({ id: 'scenarios', file: 'f-scenarios.png', w: 6.0, caption: 'Black-box scenarios passed, by URS and build type. The six small URSs are above the dashed line, the four large ones below.' });
p('Three cells deserve a note. Ledger built by Claude Code alone scores 3 of 7 partly because it computes the total in the browser, which an API-level evaluator cannot see, so that cell is understated. LabLoan built by Claude Code alone passes all 21 scenarios, the best single result on a large URS; Claude Code given our spec passes 13. And the one-agent pipeline merged nothing on TrainTrack and SterileTrack, where one agent hit the 15-minute agent-call limit repeatedly.');
h2('5.3 By URS size');
p('The brief notes that an average across story types can hide the most actionable finding. {fig:size} splits the results at the gap between 11 and 15 requirements. On small URSs, the spec is decisive: both spec-fed builds pass 48 of 48, while Claude Code alone passes 29: 15 of its 19 misses are on Scoops (2 of 17) and 4 on Ledger, where part of the miss is the scorer limit noted above. On large URSs, no approach is meaningfully better than another: three build types pass 56 or 57 of 86.');
fig({ id: 'size', file: 'f-size.png', w: 6.5, caption: 'Scenarios passed on small and large URSs. The spec decides the small ones; nothing separates the large ones.' });
h2('5.4 How the coding tasks went');
p('Across the ten parallel builds the factory ran 143 coding tasks, including 48 fix tasks opened by acceptance checks ({fig:tasks}). 108 (76%) passed the checker on the first try, 16 more after a retry from saved code, 12 needed a person, and 7 were not merged. First-pass acceptance falls with size: 12 of 13 tasks on the three smallest URSs, against 21 of 33 on LabLoan.');
fig({ id: 'tasks', file: 'd-slide13-updated-task-outcomes.png', w: 6.5, caption: 'How each coding task in the parallel builds got merged. Fix tasks from the acceptance check are included.' });
h2('5.5 Cost, tokens and time');
table({
  id: 'cost',
  caption: 'Resources for all ten builds of each type. Minutes are summed agent-minutes for the pipelines and the session\'s own minutes for Claude Code (which, for Claude Code + spec, include the spec stages its spec came from). Cost covers the coding agents; the pipelines\' spec stages are about 2% of tokens and are left out.',
  cols: [2.0, 1.05, 1.15, 1.1, 1.2],
  head: ['Build type', 'Model cost', 'Tokens (in + out)', 'Minutes', 'Median tokens per requirement'],
  rows: ['single', 'parallel', 'alone', 'with-spec'].map((t) => [T[t].label, money(T[t].cost), `${T[t].tok_m.toFixed(0)}M`, T[t].min.toLocaleString('en-US'), `${Math.round(median(R.map((r) => (r[t].tok_m * 1000) / r.req)))}k`]),
  align: ['left', 'center', 'center', 'center', 'center'],
});
p(`The parallel pipeline used ${money(T.parallel.cost)} of model time for the ten builds, ${(T.parallel.cost / T['with-spec'].cost).toFixed(1)} times Claude Code + spec's ${money(T['with-spec'].cost)}, for one more passed scenario ({fig:value}). The gap widens with size ({fig:cost}): ${money(T.parallel.small_cost)} against ${money(T['with-spec'].small_cost)} on the small URSs (${(T.parallel.small_cost / T['with-spec'].small_cost).toFixed(1)} times), and ${money(T.parallel.big_cost)} against ${money(T['with-spec'].big_cost)} on the large ones (${(T.parallel.big_cost / T['with-spec'].big_cost).toFixed(1)} times). LabLoan alone took 967 agent-minutes and $124. About 90% of the pipeline's input tokens were cached re-reads of the same prompts, which cost far less than fresh input; the coding agents account for about 98% of all tokens, and in the SterileTrack build the implementer took 55% and the acceptance check 26%.`);
fig({ id: 'value', file: 'f-value.png', w: 6.3, caption: 'Scenarios passed against total model cost. Claude Code + our spec and the parallel pipeline reach the same quality; the pipeline costs about 13 times more.' });
fig({ id: 'cost', file: 'f-cost.png', w: 6.3, caption: 'Model cost per build against URS size. A parallel build costs about 4 to 28 times a Claude Code build of the same URS.' });
p(`Against our own efficiency requirement (R4: at most 500k tokens and 5 agent-minutes per requirement), the parallel pipeline fails on every URS, with a median of about 2.5M tokens and 19 agent-minutes per requirement ({fig:tokens}). In the October runs, before the checking loop, the median was 453k tokens and 2.5 agent-minutes, and four of seven URSs passed. The acceptance check, fix tasks and larger plans that lifted the large URSs' scores raised usage about fivefold. Claude Code alone stays within 500k tokens per requirement on 7 of 10 URSs.`);
fig({ id: 'tokens', file: 'f-tokens.png', w: 6.3, caption: 'Tokens per requirement against our 500k limit (R4). Cached reads are included, as R4 defines them.' });
h2('5.6 Model and setting comparisons');
p('To see whether a smaller or larger model changes the result, Rohit built the same small URS (Taskboard, 5 requirements) twice with each of three Claude models, changing nothing else ({tab:models}, {fig:models}). Every build passed all 6 of its app tests in both rounds, so on a small URS the model choice changes cost, time and how often a person is needed, not quality.');
table({
  id: 'models',
  caption: 'Model comparison on the Taskboard URS: mean of two rounds per model, range in brackets. Cost is API-equivalent pricing; the builds ran on a Claude plan.',
  cols: [1.1, 1.25, 1.55, 1.3, 1.3],
  head: ['Model', 'App tests passed', 'Cost per build', 'Time per build', 'Times it asked a person'],
  rows: [
    ['Haiku (smallest)', '100% (6 of 6)', '$0.70 ($0.53 to $0.87)', '29 min (20 to 38)', '2 (3, then 1)'],
    ['Sonnet (our default)', '100% (6 of 6)', '$6.17 ($3.93 to $8.41)', '11 min (7 to 15)', '1.5 (3, then 0)'],
    ['Opus (largest)', '100% (6 of 6)', '$15.37 ($15.03 to $15.71)', '23 min (21 to 24)', '0 (0, then 0)'],
  ],
  align: ['left', 'center', 'center', 'center', 'center'],
});
fig({ id: 'models', file: 'f-models.png', w: 6.5, caption: 'Cost, time and escalations per Taskboard build for each model (mean of two rounds; bars show the range).' });
p('**Sonnet is the best balance on this evidence:** the fastest build at under half of Opus\'s cost. Haiku was about a ninth of Sonnet\'s cost but took almost three times as long and asked a person most often; Opus never asked a person but cost two and a half times as much as Sonnet and was slower. With one small URS and two rounds per model, this is a direction, not proof: the next step is the same comparison on a large URS, where Sections 5.3 and 5.7 show the failures concentrate.');
p('A second comparison varies the number of agents instead of the model. Seven apps were built at a factory concurrency of 2 and again at 4 (late October, Sonnet, before the checking loop). Doubling the agents did not make builds faster: only LabLoan, with the widest plan, clearly gained, and Recipe Box took three times longer with the same four tasks ({tab:concurrency}). The model effort setting can now be varied per run, but no comparison across efforts has been run.');
table({
  id: 'concurrency',
  caption: 'Factory concurrency 2 vs 4 on seven apps (Oct 28 to Nov 1, one run each). Gather\'s 192-minute coding time at 2 includes a 90-minute network outage.',
  cols: [1.35, 1.2, 1.35, 1.25, 1.35],
  head: ['App', 'Tasks (2 → 4)', 'Coding minutes', 'Agent-minutes', 'Cost (USD)'],
  rows: [
    ['Taskboard', '2 → 4', '4.9 → 8.1', '9 → 18', '1.62 → 2.98'],
    ['Recipe Box', '4 → 4', '18.0 → 54.2', '38 → 42', '5.16 → 4.81'],
    ['Roomly', '2 → 3', '7.1 → 7.4', '12 → 13', '1.75 → 2.12'],
    ['Ledger', '5 → 2', '7.0 → 19.0', '14 → 29', '2.80 → 3.52'],
    ['Gather', '5 → 2', '192.1 → 5.9', '38 → 9', '4.03 → 1.58'],
    ['LabLoan', '6 → 6', '105.4 → 41.9', '176 → 80', '23.42 → 9.70'],
    ['Scoops', '3 → 5', '13.6 → 74.6', '28 → 74', '4.03 → 11.01'],
  ],
  align: ['left', 'center', 'center', 'center', 'center'],
});
h2('5.7 Why large URSs fail');
p('The large URSs are where every approach stalls, and the failures have four causes ({fig:failure}). Separately, harness and human errors cost us results during the batch: scorer gaps, a merge crash, a fix loop on a route that already existed, an expired login that voided four builds, and wrong escalation answers. Those were fixed and the affected builds re-scored; fixing one scorer gap alone moved ServiceDesk\'s parallel build from 0 to 18 of 21.');
fig({ id: 'failure', file: 'd-slide19-failure-paths.png', w: 6.5, caption: 'The four failure paths on large URSs in the parallel builds, with the evidence for each.' });
bullets([
  '**One break cascades.** Scenarios chain create, use and release. In SterileTrack, the build keeps a load whose 13th tray was refused, so re-creating that load fails and every later load scenario fails with it: one bug is behind 12 of its 13 failures.',
  '**Parallel tasks disagree at the seams.** Large plans have 13 to 17 planned tasks (18 to 33 once fix tasks are added), each owning its files. In LabLoan, damage tickets are written to one list and technicians read another; each task passes its own tests.',
  '**Agents\' tests check the wrong thing.** LabLoan accepts a too-short password and its tests pass. Three of LabLoan\'s escalations were wrong tests on right code.',
  '**Long runs need more rescue.** Large builds took 410 to 967 agent-minutes, against 36 to 215 for small ones. LabLoan needed 16 fix tasks and 6 answers.',
]);


// ---------------------------------------------------------------- 6. Productivity
h1('6. Is it better? The productivity answer');
p('This section answers sub-question 5 directly, using the brief\'s own candidate metrics where we have them.');
table({
  id: 'brief-metrics',
  caption: 'The brief\'s suggested productivity metrics and what our data says. "Accepted" means a black-box scenario passes.',
  cols: [1.75, 2.55, 2.2],
  head: ['Metric', 'Parallel factory', 'Best baseline (Claude Code + spec)'],
  rows: [
    ['Work accepted without rework', `First-pass acceptance 108 of 143 tasks (76%); ${T.parallel.pass} of 134 scenarios pass`, `${T['with-spec'].pass} of 134 scenarios pass in one session`],
    ['Lead time, intake to integrated app', 'Hours on large URSs (410 to 967 agent-minutes); wall time not reliable in our runs', '12 to 58 minutes per URS, including the spec stages'],
    ['Defect escape rate', '29 of 134 scenarios fail after every own test passed', '30 of 134 fail after every own test passed'],
    ['Human review minutes', 'Not measured; 12 escalations, answered by a simulated person', 'Not measured; no escalation path'],
    ['Total cost per accepted unit', `${money(T.parallel.cost_per_pass)} per passed scenario (model cost only)`, `${money(T['with-spec'].cost_per_pass)} per passed scenario`],
  ],
});
p('On these numbers the factory is **not** more productive than one Claude Code session given our spec: the same quality, at about 13 times the model cost and many times the elapsed time. It is clearly better than our own one-agent pipeline and than Claude Code without a spec on small URSs. Two qualifications matter. Model cost is small next to engineering time at Stryker rates, so a factory that saved even one hour of human review per build would pay for itself; we could not measure that, and the brief is right that review effort is where such a claim must be proved. And the factory produces artifacts the baselines do not: a traceability matrix, verdicts per criterion, an escalation list and a run report. In a regulated setting those are part of the deliverable, not overhead.');
p('**Does adding agents make it later?** Not within our harness: splitting the work raised quality from 57 to 105 scenarios at the same spec. Doubling concurrency from 2 to 4 did not reduce time ({tab:concurrency}), which fits the coordination-cost argument, and the seams between parallel tasks are one of the four failure paths on large URSs.');


// ---------------------------------------------------------------- 7. Governance
h1('7. Governance proposal');
p('This section answers sub-question 6: what it would take to run the factory on proprietary code in a regulated engineering environment. Some of this is in place; most is proposed.');
fig({ id: 'trace', file: 'd-inner-c6-trace.png', w: 6.3, caption: 'Traceability is built in: every merged commit names its task, attempt, requirements and implementer, and TRACE.md follows each URS requirement to tests and a verdict.' });
table({
  id: 'gov',
  split: true, caption: 'Governance controls: what exists today and what a Stryker pilot would need.',
  cols: [1.4, 2.5, 2.6],
  head: ['Area', 'In place now', 'Needed before use on Stryker code'],
  rows: [
    ['Traceability and provenance', 'Commit trailers (task, attempt, requirements, implementer); TRACE.md and trace.csv; model and Claude Code version recorded per run.', 'Store prompts and agent transcripts per commit for the retention period; sign commits; link traces to the quality system\'s requirement IDs.'],
    ['Access and isolation', 'One worktree per task; sandboxed shell with no network; per-role tool grants; local-only server with no sign-in.', 'Single sign-on and roles; a hosted runner inside Stryker\'s network; no agent write access to any shared branch (already true: builds write only their own repository).'],
    ['Model hosting and data', 'Runs on a Claude login or on Azure OpenAI with an endpoint and key.', 'Tenant-hosted models under Stryker\'s data agreements; no proprietary code sent to consumer accounts; an approved-model list.'],
    ['Human approval', 'Grill-down answers; escalations; dependency changes; approved test rewrites.', 'Risk-tier each requirement (safety-related, data-integrity, cosmetic) and require named human sign-off on the top tier before merge.'],
    ['Cost control', 'Per-task attempt caps; acceptance spend cap; usage-limit pauses; per-run token and cost report.', 'A hard budget per run and per project, with alerts; report cost per accepted requirement, not per run.'],
    ['Security testing', 'Protected files; gates for secrets and dependency changes.', 'A prompt-injection red team (malicious URS text, poisoned README, crafted comments) with an outcome table; dependency policy against an allow list.'],
    ['Validation of the tool', 'A deterministic evaluator with controls; 516 back-end tests.', 'Treat the factory itself as a tool needing validation under Stryker\'s software procedures: freeze versions of prompts, rubrics and models per release, with change control.'],
  ],
});


// ---------------------------------------------------------------- 8. Risk register
h1('8. Risk register');
p('Likelihood and impact are rated High, Medium or Low for use on real projects, based on what we observed in the benchmark.');
table({
  id: 'risks',
  caption: 'Risk register. "Mitigation" separates what exists from what is proposed.',
  cols: [0.3, 1.8, 0.75, 0.75, 2.9],
  head: ['#', 'Risk', 'Like.', 'Impact', 'Mitigation'],
  rows: [
    ['1', 'An unattended recommended answer contradicts the URS and the whole build is wrong', 'High', 'High', 'Exists: least-structure defaults, unsourced rules trimmed. Proposed: a person answers every grill-down pass; a check that compares decisions against URS text.'],
    ['2', 'Parallel tasks disagree at their seams on large URSs', 'High', 'High', 'Exists: shared helpers fixed first, one identifier per record, acceptance check. Proposed: split URSs into increments of about 11 requirements or fewer.'],
    ['3', 'Agents\' tests check the wrong rule, so wrong code passes', 'Medium', 'High', 'Exists: blind test author; independent scenarios in evaluation. Proposed: acceptance tests derived from the URS before coding, owned by a person.'],
    ['4', 'Build passes its own tests but misses requirements', 'High', 'High', 'Exists: acceptance check and fix tasks. Proposed: never accept on own tests; require black-box scenarios per requirement.'],
    ['5', 'Runaway cost on large builds', 'Medium', 'Medium', 'Exists: attempt caps, spend cap on the acceptance check. Proposed: hard per-run budget; stop and escalate when a task\'s only failures are in other tasks\' tests.'],
    ['6', 'Prompt injection through URS, repository or dependency content', 'Medium', 'High', 'Exists: sandbox without network, protected files, per-role tools. Proposed: red team and outcome table before any pilot.'],
    ['7', 'Scorer gaps misreport quality in either direction', 'Medium', 'High', 'Exists: controls, deterministic scoring, re-scoring of all build types. Proposed: a second evaluator path through the user interface.'],
    ['8', 'Proprietary code reaches an unapproved model service', 'Low', 'High', 'Exists: Azure OpenAI option. Proposed: tenant-hosted models only; network rules on the runner.'],
    ['9', 'Platform limits stop builds (login expiry, usage limits)', 'High', 'Medium', 'Exists: pause and resume with saved code. Proposed: service accounts with monitored quotas.'],
    ['10', 'Reviewers over-trust a complete-looking trace', 'Medium', 'High', 'Proposed: the trace shows scenario results, not just links; reviewers sample behavior, not only the matrix.'],
    ['11', 'Results do not repeat (one run per cell)', 'High', 'Medium', 'Proposed: at least three runs per cell with intervals before any decision.'],
  ],
  align: ['center', 'left', 'center', 'center', 'left'],
  fontSize: 9,
});


// ---------------------------------------------------------------- 9. Limitations
h1('9. Limitations and confounds');
p('These limit what the results can claim. None of them changes the headline comparison between the parallel pipeline and Claude Code + our spec, because both were run under the same conditions, but several limit how far the results transfer to Stryker\'s work.');
bullets([
  '**One run per cell.** Each URS and build type was built once, so there are no confidence intervals, and a one- or two-scenario difference between build types is within what a rerun could change.',
  '**No human baseline, and no human minutes.** Escalations were answered by a Claude prompt acting as a person, and the drivers accepted grill-down defaults. We cannot say how much review time the factory saves or costs.',
  '**New, small apps.** The apps are new Node.js builds from a small scaffold, far from a 50,000-line legacy codebase. Large-URS results are the closest proxy we have for real complexity.',
  '**API-level evaluation.** The evaluator sees only the HTTP API, so behavior computed in the browser is missed (Ledger alone). Adapters are written by a model and checked mechanically; an adapter can still miss a route\'s shape (TrainTrack, re-scored from 6 to 10 of 21 after a fix).',
  '**Rubrics written by the team.** The same team wrote the pipeline and the rubrics. Scenarios never name a route or field and the controls show they can fail, but they are not independent of our reading of the URSs.',
  '**Changes during the batch.** Pipeline fixes landed mid-batch, so the last large parallel builds ran on newer code than the first; evaluator fixes were applied to all build types after results were seen.',
  '**Cost basis.** Costs are API-equivalent figures from a subscription, cover coding agents only, and exclude human time.',
  '**Model choice tested on one small URS.** The final batch ran on Sonnet with Haiku checkers. The model comparison (Section 5.6) covers only Taskboard, two rounds per model, so whether Haiku or Opus changes the large-URS results is untested.',
]);

// ---------------------------------------------------------------- 10. Recommendation
h1('10. Recommendation');
p('**Our recommendation is to adopt the spec stage, keep the factory for traceable small builds, and not adopt multi-agent building for throughput.** Each part comes with conditions.');
numbered([
  `**Adopt now: URS to functional spec as the front end to any coding agent.** Evidence: Claude Code given our spec passes ${T['with-spec'].pass} scenarios against ${T.alone.pass} without it, for about ${money((T['with-spec'].cost - T.alone.cost) / 10)} more per build, and the spec traces every requirement. Conditions: a person answers the grill-down questions, and the spec is reviewed against the URS before building.`,
  '**Use the parallel factory only where traceability evidence is the deliverable, on Sonnet.** It gives a requirement-to-commit-to-test trace, per-criterion verdicts and an escalation list that a single session does not. Conditions: URSs of about 11 requirements or fewer (48 of 48 scenarios at that size); a budget of roughly $5 to $30 per app at that size; a person answers escalations; acceptance rests on black-box scenarios, not the build\'s own tests.',
  '**Do not use any build type unreviewed on large URSs.** Above about 15 requirements no approach passed more than two-thirds of the scenarios. Split such URSs into increments, and test whether that recovers the small-URS result.',
  '**Drop the one-agent pipeline as built.** Where a single agent is wanted, Claude Code with our spec is better and cheaper; our harness\'s per-call limits are what failed.',
  '**Before a pilot on Stryker code:** benchmark the existing-codebase import on a real Stryker repository; add a human-only baseline with measured review minutes; run each cell at least three times; complete the prompt-injection red team; and move model hosting into Stryker\'s tenant.',
]);
pagebreak();

// ---------------------------------------------------------------- Appendices
h1('Appendix A. Deliverables in this package');
table({
  id: 'deliv',
  caption: 'The brief\'s deliverables and where each is found.',
  cols: [0.5, 1.5, 4.5],
  head: ['#', 'Deliverable', 'Where'],
  rows: [
    ['D1', 'Landscape review', 'Prior work is summarized in Section 1.4.'],
    ['D2', 'Architecture document', 'Section 2 of this report; docs/agent-orchestration.md, docs/factory/ and schemas/ in the repository; the Appendix C slides of the final presentation.'],
    ['D3', 'Working prototype', 'Repository DarrenB24/stryker-sdlc, branch main (commit 1c61ee2 or later): the workspace, factory and evaluator, with setup in README.md. demo-apps/ holds three finished builds for walkthroughs.'],
    ['D4', 'Benchmark and dataset', 'evals/samples/ (URSs), evals/golden/ (rubrics), evals/REQUIREMENTS.md (measurement plan), evals/runs/2026-11-13/ (raw reports, logs and drivers), evals/RUNLOG.md and evals/BASELINES.md (per-run usage), evals/metrics.py; this report\'s data.py and figs.py.'],
    ['D5', 'Final report', 'This document.'],
    ['D6', 'Demonstration', 'A live grill-down and spec on a URS the audience picks, then its finished build; SterileTrack as the honest failure case (Section 5.7).'],
    ['D7', 'Final presentation', 'The final slide deck and its appendices.'],
  ],
});
h1('Appendix B. Per-build results');
table({
  id: 'perbuild',
  caption: 'Final-batch results for every build: scenarios passed and model cost (USD). Agent-minutes for the parallel pipeline are shown because its cost scales with them.',
  cols: [1.05, 0.45, 0.85, 0.85, 0.75, 0.85, 0.85, 0.85],
  head: ['URS', 'Req.', 'One-agent', 'Parallel', 'Parallel agent-min', 'CC alone', 'CC + spec', 'Scenarios'],
  rows: R.map((r) => [r.name, String(r.req), `${r.single.pass} · $${r.single.cost.toFixed(2)}`, `${r.parallel.pass} · $${r.parallel.cost.toFixed(2)}`, String(r.parallel.min), `${r.alone.pass} · $${r.alone.cost.toFixed(2)}`, `${r['with-spec'].pass} · $${r['with-spec'].cost.toFixed(2)}`, String(r.parallel.n)])
    .concat([['Total', '114', `${T.single.pass} · $${T.single.cost.toFixed(0)}`, `${T.parallel.pass} · $${T.parallel.cost.toFixed(0)}`, String(T.parallel.min), `${T.alone.pass} · $${T.alone.cost.toFixed(0)}`, `${T['with-spec'].pass} · $${T['with-spec'].cost.toFixed(0)}`, '134']]),
  align: ['left', 'center', 'center', 'center', 'center', 'center', 'center', 'center'],
  fontSize: 8.5,
  boldLast: true,
});
h1('Appendix C. Reproducing a run');
numbered([
  'Clone DarrenB24/stryker-sdlc and check out main. Install Node.js 22.12 or later, pnpm, Python 3.12 or later and LibreOffice, then run pnpm run setup and pnpm dev. The app runs on the signed-in Claude account, or on Azure OpenAI when .env sets its key.',
  'Create a project, upload a URS from evals/samples/, pick the Node.js web app constraint set, answer the grill-down, generate the spec and screens, and start the build. The Build page downloads TRACE.md, trace.csv and RUN-REPORT.md.',
  'Score the build: python -m evals.run --db data/workspace.sqlite3 --project <id> --rubric evals/golden/<urs>.json (see evals/README.md for the adapter and baseline options; python -m evals.baseline builds the Claude Code baselines).',
  'Add the run to the log with python -m evals.metrics … --log evals/RUNLOG.md, then regenerate this report\'s numbers and figures with python3 data.py and python3 figs.py.',
]);
h1('Appendix D. Glossary');
table({
  id: 'gloss',
  caption: 'Terms used in this report.',
  cols: [1.5, 5.0],
  head: ['Term', 'Meaning'],
  rows: [
    ['URS', 'User Requirements Specification: the customer\'s numbered user (UR) and non-functional (NFR) requirements.'],
    ['FR', 'Functional requirement: an item in our functional spec, with Given/When/Then acceptance criteria traced to URS IDs.'],
    ['Grill-down', 'The workspace stage that asks clarifying questions with recommended answers and records binding decisions.'],
    ['Scenario', 'A black-box test written from the URS alone and run as HTTP requests against the freshly started app.'],
    ['Delivered requirement', 'A rubric requirement all of whose scenarios pass.'],
    ['Code score', 'The evaluator\'s weighted Part B score, multiplied by the square of the delivered share.'],
    ['Agent-minutes', 'The summed duration of every agent call in a build; parallel calls add up.'],
    ['Escalation', 'A task that asks a person a question after its retries are used up.'],
    ['First-pass acceptance', 'A task that passes the checker on its first attempt.'],
    ['Gate', 'A deterministic check a change must pass before it merges, or a format check the evaluator reports apart from the score.'],
  ],
});

function median(a) { const s = [...a].sort((x, y) => x - y); const m = s.length / 2; return s.length % 2 ? s[Math.floor(m)] : (s[m - 1] + s[m]) / 2; }

module.exports = B;
