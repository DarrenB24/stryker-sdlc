// UR-004: assign an approver, reassign until decided; non-approvers and decided requests are refused.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.BASE_URL;
const tag = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function call(method, path, body) {
  const res = await fetch(new URL(path, BASE), { method, headers: { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  return { status: res.status, body: text ? JSON.parse(text) : null };
}

test('assigning sets status assigned, and reassigning changes the approver', async () => {
  const [one, two] = [`Fay ${tag}`, `Gus ${tag}`];
  await call('POST', '/api/approvers', { name: one });
  await call('POST', '/api/approvers', { name: two });
  const request = await call('POST', '/api/requests', { title: `Assign me ${tag}`, requester: 'Ana', priority: 'medium' });
  const assigned = await call('PUT', `/api/requests/${request.body.id}/assignee`, { approver: one, manager: 'Max' });
  assert.equal(assigned.status, 200);
  assert.equal(assigned.body.status, 'assigned');
  assert.equal(assigned.body.assignee, one);
  const reassigned = await call('PUT', `/api/requests/${request.body.id}/assignee`, { approver: two, manager: 'Max' });
  assert.equal(reassigned.status, 200);
  assert.equal(reassigned.body.assignee, two);
});

test('assigning someone who is not an approver is refused', async () => {
  const request = await call('POST', '/api/requests', { title: `Nobody ${tag}`, requester: 'Ana', priority: 'low' });
  const res = await call('PUT', `/api/requests/${request.body.id}/assignee`, { approver: `Not an approver ${tag}`, manager: 'Max' });
  assert.equal(res.status, 400);
  const after = await call('GET', `/api/requests/${request.body.id}`);
  assert.equal(after.body.status, 'submitted');
});

test('a decided request cannot be reassigned', async () => {
  const [one, two] = [`Hal ${tag}`, `Ivy ${tag}`];
  await call('POST', '/api/approvers', { name: one });
  await call('POST', '/api/approvers', { name: two });
  const request = await call('POST', '/api/requests', { title: `Decided ${tag}`, requester: 'Ana', priority: 'low' });
  await call('PUT', `/api/requests/${request.body.id}/assignee`, { approver: one, manager: 'Max' });
  const decided = await call('POST', `/api/requests/${request.body.id}/decision`, { approver: one, decision: 'approved' });
  assert.equal(decided.status, 200);
  const res = await call('PUT', `/api/requests/${request.body.id}/assignee`, { approver: two, manager: 'Max' });
  assert.equal(res.status, 409);
});
