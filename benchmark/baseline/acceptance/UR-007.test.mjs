// UR-007: how many requests there are in total and in each status.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.BASE_URL;
const tag = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function call(method, path, body) {
  const res = await fetch(new URL(path, BASE), { method, headers: { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  return { status: res.status, body: text ? JSON.parse(text) : null };
}

test('the counts follow requests through submitted, assigned, approved and rejected', async () => {
  const before = await call('GET', '/api/requests-count');
  assert.equal(before.status, 200);
  const approver = `Ola ${tag}`;
  await call('POST', '/api/approvers', { name: approver });
  const ids = [];
  for (const n of [1, 2, 3, 4]) ids.push((await call('POST', '/api/requests', { title: `Count ${n} ${tag}`, requester: 'Ana', priority: 'low' })).body.id);
  for (const id of ids.slice(1)) await call('PUT', `/api/requests/${id}/assignee`, { approver, manager: 'Max' });
  await call('POST', `/api/requests/${ids[2]}/decision`, { approver, decision: 'approved' });
  await call('POST', `/api/requests/${ids[3]}/decision`, { approver, decision: 'rejected', reason: 'Not needed' });
  const after = await call('GET', '/api/requests-count');
  const delta = key => after.body[key] - before.body[key];
  assert.deepEqual({ total: delta('total'), submitted: delta('submitted'), assigned: delta('assigned'), approved: delta('approved'), rejected: delta('rejected') },
    { total: 4, submitted: 1, assigned: 1, approved: 1, rejected: 1 });
});
