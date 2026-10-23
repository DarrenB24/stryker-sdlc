// UR-006: every request keeps a history of each action, who took it and when.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.BASE_URL;
const tag = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function call(method, path, body) {
  const res = await fetch(new URL(path, BASE), { method, headers: { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  return { status: res.status, body: text ? JSON.parse(text) : null };
}

test('submitting, assigning and deciding are recorded in order with a timestamp and the person', async () => {
  const [requester, manager, approver] = [`Requester${tag}`, `Manager${tag}`, `Approver${tag}`];
  await call('POST', '/api/approvers', { name: approver });
  const request = await call('POST', '/api/requests', { title: `History ${tag}`, requester, priority: 'low' });
  await call('PUT', `/api/requests/${request.body.id}/assignee`, { approver, manager });
  await call('POST', `/api/requests/${request.body.id}/decision`, { approver, decision: 'approved' });
  const after = await call('GET', `/api/requests/${request.body.id}`);
  const history = after.body.history;
  assert.ok(Array.isArray(history) && history.length >= 3, JSON.stringify(history));
  const names = [requester, manager, approver];
  const positions = names.map(name => history.findIndex(h => JSON.stringify(h).includes(name)));
  assert.ok(positions.every(p => p >= 0), `every person is named: ${JSON.stringify(history)}`);
  assert.deepEqual([...positions].sort((a, b) => a - b), positions, 'events are in the order they happened');
  for (const p of positions) assert.ok(!Number.isNaN(Date.parse(history[p].at)), `event ${p} has a timestamp`);
});
