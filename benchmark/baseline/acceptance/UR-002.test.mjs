// UR-002: list requests newest first, filter by status and search by title.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.BASE_URL;
const tag = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function call(method, path, body) {
  const res = await fetch(new URL(path, BASE), { method, headers: { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  return { status: res.status, body: text ? JSON.parse(text) : null };
}
const pause = ms => new Promise(done => setTimeout(done, ms));

test('requests are listed newest first and found by a word in the title', async () => {
  const first = await call('POST', '/api/requests', { title: `Older printer fault ${tag}`, requester: 'Ana', priority: 'low' });
  await pause(20);
  const second = await call('POST', '/api/requests', { title: `Newer laptop swap ${tag}`, requester: 'Ben', priority: 'medium' });
  assert.equal(first.status, 201);
  assert.equal(second.status, 201);
  const listed = await call('GET', `/api/requests?q=${tag}`);
  assert.deepEqual(listed.body.map(r => r.id), [second.body.id, first.body.id]);
  const searched = await call('GET', `/api/requests?q=${encodeURIComponent('laptop swap ' + tag)}`);
  assert.deepEqual(searched.body.map(r => r.id), [second.body.id]);
});

test('filtering by a status shows only requests with that status', async () => {
  const created = await call('POST', '/api/requests', { title: `Filter me ${tag}`, requester: 'Ana', priority: 'low' });
  const submitted = await call('GET', '/api/requests?status=submitted');
  assert.equal(submitted.status, 200);
  assert.ok(submitted.body.length >= 1);
  assert.ok(submitted.body.every(r => r.status === 'submitted'));
  assert.ok(submitted.body.some(r => r.id === created.body.id));
  const approved = await call('GET', '/api/requests?status=approved');
  assert.ok(approved.body.every(r => r.status === 'approved'));
  assert.ok(!approved.body.some(r => r.id === created.body.id));
});
