// UR-005: an approver's queue, approving and rejecting (a rejection needs a reason), and only the assignee decides.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.BASE_URL;
const tag = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function call(method, path, body) {
  const res = await fetch(new URL(path, BASE), { method, headers: { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  return { status: res.status, body: text ? JSON.parse(text) : null };
}
async function assignedTo(approver, title) {
  const request = await call('POST', '/api/requests', { title: `${title} ${tag}`, requester: 'Ana', priority: 'medium' });
  await call('PUT', `/api/requests/${request.body.id}/assignee`, { approver, manager: 'Max' });
  return request.body.id;
}

test('the queue lists only undecided requests assigned to that approver, and approving removes one', async () => {
  const [me, other] = [`Jo ${tag}`, `Kim ${tag}`];
  await call('POST', '/api/approvers', { name: me });
  await call('POST', '/api/approvers', { name: other });
  const mine = await assignedTo(me, 'Mine');
  const theirs = await assignedTo(other, 'Theirs');
  const queue = await call('GET', `/api/approvals?approver=${encodeURIComponent(me)}`);
  assert.equal(queue.status, 200);
  assert.deepEqual(queue.body.map(r => r.id), [mine]);
  assert.ok(!queue.body.some(r => r.id === theirs));
  const approved = await call('POST', `/api/requests/${mine}/decision`, { approver: me, decision: 'approved' });
  assert.equal(approved.status, 200);
  assert.equal(approved.body.status, 'approved');
  const after = await call('GET', `/api/approvals?approver=${encodeURIComponent(me)}`);
  assert.deepEqual(after.body, []);
});

test('rejecting needs a reason', async () => {
  const me = `Lee ${tag}`;
  await call('POST', '/api/approvers', { name: me });
  const id = await assignedTo(me, 'Reject me');
  const without = await call('POST', `/api/requests/${id}/decision`, { approver: me, decision: 'rejected' });
  assert.equal(without.status, 400);
  const withReason = await call('POST', `/api/requests/${id}/decision`, { approver: me, decision: 'rejected', reason: 'Duplicate request' });
  assert.equal(withReason.status, 200);
  assert.equal(withReason.body.status, 'rejected');
});

test('deciding a request assigned to someone else is refused', async () => {
  const [me, other] = [`Mo ${tag}`, `Ned ${tag}`];
  await call('POST', '/api/approvers', { name: me });
  await call('POST', '/api/approvers', { name: other });
  const id = await assignedTo(other, 'Not mine');
  const res = await call('POST', `/api/requests/${id}/decision`, { approver: me, decision: 'approved' });
  assert.equal(res.status, 403);
  const after = await call('GET', `/api/requests/${id}`);
  assert.equal(after.body.status, 'assigned');
});
