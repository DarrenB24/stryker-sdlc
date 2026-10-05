import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { renderRequestList } from '../public/features/requests.js';

test('a requester submits a request and it is listed as submitted', async () => {
  const app = await createApp();
  const created = await app.inject('POST', '/api/requests', { title: 'New laptop', requester: 'Sam', priority: 'high' });
  assert.equal(created.status, 201);
  assert.equal(created.body.status, 'submitted');
  const list = await app.inject('GET', '/api/requests');
  assert.equal(list.body.length, 1);
  assert.equal(list.body[0].title, 'New laptop');
});

test('missing fields and an unknown priority are rejected with 400', async () => {
  const app = await createApp();
  assert.equal((await app.inject('POST', '/api/requests', { requester: 'Sam' })).status, 400);
  const bad = await app.inject('POST', '/api/requests', { title: 'x', requester: 'Sam', priority: 'urgent' });
  assert.equal(bad.status, 400);
  assert.match(bad.body.error, /priority/);
});

test('requests can be filtered by status and searched by title', async () => {
  const app = await createApp();
  await app.inject('POST', '/api/requests', { title: 'Desk chair', requester: 'Ana' });
  await app.inject('POST', '/api/requests', { title: 'Monitor arm', requester: 'Ana' });
  assert.equal((await app.inject('GET', '/api/requests?q=chair')).body.length, 1);
  assert.equal((await app.inject('GET', '/api/requests?status=approved')).body.length, 0);
  assert.equal((await app.inject('GET', '/api/requests?status=nope')).status, 400);
  assert.equal((await app.inject('GET', '/api/requests/missing')).status, 404);
});

test('the list escapes user text', () => {
  const markup = renderRequestList([{ title: '<script>', requester: 'A', priority: 'low', status: 'submitted', createdAt: '', history: [] }]);
  assert.ok(markup.includes('&lt;script&gt;'));
  assert.ok(!markup.includes('<script>'));
});
