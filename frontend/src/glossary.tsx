// Plain-language explanations shown on hover or focus for the workspace's jargon (after DarrenB24/stryker_sdlc2's
// glossary and Term), written for this app's own flow and words.
import type {ReactNode} from 'react';

export const GLOSSARY={
 'URS':'User Requirements Specification: the business requirements (UR-###) and non-functional requirements (NFR-###) the app must meet.',
 'Grill-down':'An AI reviewer reads the URS against the constraints, finds gaps and ambiguity, and asks you multiple-choice questions, each with a recommended answer.',
 'Functional spec':'What the system will do to meet the URS: functional requirements (FR-###) with Given/When/Then criteria, the data model, the API operations and the screens.',
 'Constraints':'The settled technology and architecture every agent must build within: stack, front end, storage, sign-in, deployment, compliance and coding standards.',
 'Build plan':'The functional spec split into build tasks with dependencies; tasks that don\'t touch the same files run at the same time.',
 'Contract':'The interface a task promises before its code exists (routes, request and response shapes, exported functions), so tasks that depend on it can be written at the same time.',
 'Acceptance criterion':'A testable Given/When/Then condition. A blind test author writes a test for it and a checker confirms the code meets it.',
 'Repair round':'After a failed check, the same attempt gets the failing tests and findings and fixes them, before it counts as a failed attempt.',
 'Attempt':'One full try at a task: plan, code, tests and checks. After three failed attempts the task is escalated to you.',
 'Escalated':'The task failed its checks on every attempt. It asks you one question; only this task waits, the rest keep building.',
 'Change request':'The planner found the task contradicts the spec or the constraints and asks you rather than guessing.',
 'Needs a look':'Merged after passing every check, but the checker left advisory notes worth a human glance.',
 'Traceability':'Every URS requirement linked to the functional requirements that carry it, the task that built each, its commit, its tests and the checker\'s verdict.',
 'Cached tokens':'Prompt tokens the model read from its cache instead of processing again. They still count as input but cost far less.',
 'Agent time':'Time the agents spent working, added up across all of them. More than the wall clock when several work at once.',
 'Integration check':'After a task merges, the whole test suite runs on the combined code, so one task can\'t silently break another.',
} as const;

export function Term({k,children}:{k:keyof typeof GLOSSARY;children?:ReactNode}){
 return <span className="term" tabIndex={0} data-tip={GLOSSARY[k]}>{children??k}</span>;
}
