// NFR-001: invalid input gets 400 with {error}, an unknown request 404, and nothing changes.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.BASE_URL;
const tag = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function call(method, path, body) {
  const res = await fetch(new URL(path, BASE), { method, headers: { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  let parsed = null;
  try { parsed = text ? JSON.parse(text) : null; } catch { parsed = text; }
  return { status: res.status, body: parsed };
}

test('invalid input is answered with 400 and an error message, and changes nothing', async () => {
  const approver = `Pat ${tag}`;
  await call('POST', '/api/approvers', { name: approver });
  const request = await call('POST', '/api/requests', { title: `Valid ${tag}`, requester: 'Ana', priority: 'low' });
  const before = await call('GET', `/api/requests/${request.body.id}`);
  const invalid = [
    ['POST', '/api/requests', { title: '', requester: 'Ana', priority: 'low' }],
    ['POST', '/api/requests', { title: 'x'.repeat(121), requester: 'Ana', priority: 'low' }],
    ['POST', '/api/approvers', {}],
    ['PUT', `/api/requests/${request.body.id}/assignee`, { approver }],
    ['POST', `/api/requests/${request.body.id}/decision`, { approver, decision: 'maybe' }],
    ['GET', '/api/requests?status=lost'],
  ];
  for (const [method, path, body] of invalid) {
    const res = await call(method, path, body);
    assert.equal(res.status, 400, `${method} ${path} ${JSON.stringify(body)}`);
    assert.equal(typeof res.body?.error, 'string', `${method} ${path} answers {error}`);
  }
  const after = await call('GET', `/api/requests/${request.body.id}`);
  assert.deepEqual(after.body, before.body);
});

test('an unknown request gets 404', async () => {
  for (const [method, path, body] of [['GET', '/api/requests/does-not-exist'], ['PUT', '/api/requests/does-not-exist/assignee', { approver: `Pat ${tag}`, manager: 'Max' }],
    ['POST', '/api/requests/does-not-exist/decision', { approver: `Pat ${tag}`, decision: 'approved' }]]) {
    const res = await call(method, path, body);
    assert.equal(res.status, 404, `${method} ${path}`);
  }
});
