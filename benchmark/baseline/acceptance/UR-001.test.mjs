// UR-001: submit a request with a title, name, priority and optional description; it is saved as submitted.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.BASE_URL;
const tag = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function call(method, path, body) {
  const res = await fetch(new URL(path, BASE), { method, headers: { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  return { status: res.status, body: text ? JSON.parse(text) : null };
}

test('a complete request is saved with status submitted', async () => {
  const res = await call('POST', '/api/requests', { title: `Replace badge reader ${tag}`, requester: 'Ana', priority: 'high', description: 'Door 3' });
  assert.equal(res.status, 201);
  assert.equal(res.body.status, 'submitted');
  assert.equal(res.body.priority, 'high');
  const listed = await call('GET', `/api/requests?q=${tag}`);
  assert.equal(listed.status, 200);
  assert.deepEqual(listed.body.map(r => r.id), [res.body.id]);
});

test('a request without a title or a name, or with another priority, is refused and not saved', async () => {
  const refused = tag + 'refused';
  for (const body of [{ requester: 'Ana', priority: 'low', description: refused }, { title: `No name ${refused}`, priority: 'low' },
    { title: `Bad priority ${refused}`, requester: 'Ana', priority: 'urgent' }]) {
    const res = await call('POST', '/api/requests', body);
    assert.equal(res.status, 400, JSON.stringify(body));
    assert.equal(typeof res.body.error, 'string');
  }
  const listed = await call('GET', `/api/requests?q=${refused}`);
  assert.deepEqual(listed.body, []);
});
