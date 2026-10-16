// Ready-to-send example prompts for every drafting chat. The first prompt of each list is the default: it is
// shown as the placeholder and sent when the user presses Generate/Send with an empty box, so a first-time
// user can see a full example run without writing anything. Each one also models a good prompt: who the
// users are, what to focus on, and what a reviewer should be able to check.
export type ExamplePrompt={label:string;prompt:string};

export const examplePrompts:Record<string,ExamplePrompt[]>={
 // Draft URS, first draft (no URS yet).
 sources:[
  {label:'Request intake system',prompt:'Create a URS for an intake system used by requesters, operations managers, and approvers. Focus on routing, permissions, exception handling, and measurable response times. Requesters submit and track requests; operations managers triage and assign them; approvers approve or reject with a recorded reason. Include audit trail, role-based access, email notifications, and an availability target.'},
  {label:'Equipment maintenance tracker',prompt:'Create a URS for a hospital equipment maintenance tracker used by biomedical technicians, department managers, and quality auditors. Cover scheduling preventive maintenance, logging repairs, flagging overdue equipment, and producing audit-ready history per device. Include data retention, electronic record integrity, and response-time requirements for the work-order list.'},
  {label:'Training records portal',prompt:'Create a URS for a training records portal used by employees, line managers, and compliance administrators. Cover assigning required courses by role, tracking completion and expiry, reminders before expiry, and exporting records for inspections. Include single sign-on, permissions by role, and measurable reporting performance.'},
 ],
 // Draft URS, refining an existing draft in the drafting conversation.
 urs:[
  {label:'Tighten acceptance criteria',prompt:'Review every user requirement and make its acceptance criteria measurable and testable. Replace vague words like "fast", "easy" or "secure" with specific numbers, roles or conditions. Do not change the requirement IDs.'},
  {label:'Fill gaps',prompt:'List the gaps you see in this URS (missing roles, error handling, data retention, audit trail, accessibility) and add requirements for the most important ones. Mark anything you had to assume as needing confirmation.'},
  {label:'Add non-functional requirements',prompt:'Add non-functional requirements for availability, performance, security, backup and recovery, and usability, each with a measurable target that a tester could verify.'},
 ],
 techspec:[
  {label:'Draft from the URS',prompt:'Derive the technical requirements from the approved URS. Trace each one to its UR/NFR parents, include the derived steps users never state (validation, logging, error handling, migrations), and give each a verification method and acceptance criteria.'},
  {label:'Cover security and audit',prompt:'Strengthen the security and compliance technical requirements: authentication, role-based authorization, audit trail of every record change, encryption in transit and at rest, and session timeout. Trace each to the requirements it supports.'},
  {label:'Close lost steps',prompt:'Find user requirements that have no technical requirement yet and add the missing technical requirements for them, keeping existing TR IDs stable.'},
 ],
 design:[
  {label:'Draft the architecture',prompt:'Design a simple, maintainable architecture for this system from the approved URS and technical spec: main components, data model, integrations, and how a request flows end to end. Include a diagram and note which requirements each component satisfies.'},
  {label:'Simplify',prompt:'Simplify the design. Remove components that no requirement needs, and explain any remaining trade-offs in one or two sentences each.'},
  {label:'Add error handling',prompt:'Add how the design handles failures: invalid input, an unavailable integration, a timeout, and partial saves. Show where each is handled in the diagram.'},
 ],
 backlog:[
  {label:'Plan the backlog',prompt:'Break the approved requirements into epics, then user stories in the form "As a <role>, I want <goal> so that <benefit>", each with testable acceptance criteria and the requirement IDs it delivers.'},
  {label:'Smaller stories',prompt:'Split any user story that would take more than a few days into smaller stories that can each be delivered and demonstrated on their own.'},
  {label:'Order by priority',prompt:'Order the epics and stories so the smallest end-to-end working slice comes first, then the highest-risk work. Explain the order briefly.'},
 ],
 code:[
  {label:'Plan the build',prompt:'Turn the approved design and backlog into implementation tasks. Give each task clear instructions, the requirement and TR IDs it covers, its dependencies, a narrow write scope (files or folders), and checks that prove it works. Group independent tasks so they can run in parallel.'},
  {label:'Add tests to every task',prompt:'Make sure every task has at least one automated check (a unit or integration test command) that fails before the change and passes after it.'},
  {label:'Reduce conflicts',prompt:'Review write scopes and dependencies so no two tasks in the same parallel wave edit the same files.'},
 ],
 qa:[
  {label:'Draft the test plan',prompt:'Write test cases that cover every user requirement: the normal path, invalid input, permission checks, and the measurable targets in the non-functional requirements. Give each case numbered steps and an expected result, and trace it to its requirement IDs.'},
  {label:'Add negative tests',prompt:'Add negative and boundary test cases: missing or invalid data, unauthorized users, duplicate submissions, and limits at and just beyond each measurable target.'},
  {label:'Check coverage',prompt:'List any requirement that has no test case and add test cases for each.'},
 ],
 documentation:[
  {label:'Draft the documentation',prompt:'Document how the system behaves for each user role: the main screens, the actions they can take, the rules applied, and what happens on errors. Trace each documented behaviour to its requirement IDs.'},
  {label:'Write for new users',prompt:'Rewrite the documentation for a first-time user with no technical background: short sentences, step-by-step tasks, and a short glossary of terms.'},
  {label:'Document interfaces',prompt:'Add a section for each external interface: what data is exchanged, its format, how errors are reported, and who owns it.'},
 ],
 handoff:[
  {label:'Draft the runbook',prompt:'Write a support handoff runbook: how to check the system is healthy, the most likely incidents and how to resolve each, backup and restore steps, user access requests, and escalation contacts by role. Give each procedure a completion check.'},
  {label:'Add incident procedures',prompt:'Add step-by-step procedures for an outage, a failed integration, and a data correction request, with who to notify and how to confirm the issue is resolved.'},
  {label:'Routine operations',prompt:'Add the routine daily, weekly and monthly operational checks, with what "good" looks like for each.'},
 ],
};

export const defaultPrompt=(stage:string)=>examplePrompts[stage]?.[0]?.prompt||'';

// One-click example chips under a prompt box. Picking one fills the box so it can be edited before sending.
export function PromptExamples({stage,onPick,disabled}:{stage:string;onPick:(prompt:string)=>void;disabled?:boolean}){
 const examples=examplePrompts[stage];if(!examples?.length)return null;
 return <div className="prompt-examples"><span>Try an example</span>{examples.map(example=><button type="button" key={example.label} title={example.prompt} disabled={disabled} onClick={()=>onPick(example.prompt)}>{example.label}</button>)}</div>;
}
