import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';

test('counts requests in total and by status', async () => {
  const app = await createApp();
  assert.deepEqual((await app.inject('GET', '/api/requests-count')).body, { total: 0, submitted: 0, assigned: 0, approved: 0, rejected: 0 });
  await app.inject('POST', '/api/requests', { title: 'New laptop', requester: 'Sam', priority: 'high' });
  await app.inject('POST', '/api/requests', { title: 'Desk lamp', requester: 'Ana' });
  const counts = (await app.inject('GET', '/api/requests-count')).body;
  assert.equal(counts.total, 2);
  assert.equal(counts.submitted, 2);
});
