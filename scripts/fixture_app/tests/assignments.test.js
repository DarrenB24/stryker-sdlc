import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { assignableRows } from '../public/features/assignments.js';

async function setup() {
  const app = await createApp();
  const request = app.store.collection('requests').insert({ title: 'Access badge', requester: 'Lee', priority: 'low', status: 'submitted', assignee: null, history: [] });
  await app.inject('POST', '/api/approvers', { name: 'Priya' });
  await app.inject('POST', '/api/approvers', { name: 'Omar' });
  return { app, request };
}

test('a manager assigns and then reassigns an approver', async () => {
  const { app, request } = await setup();
  const first = await app.inject('PUT', `/api/requests/${request.id}/assignee`, { approver: 'Priya', manager: 'Dana' });
  assert.equal(first.status, 200);
  assert.equal(first.body.status, 'assigned');
  const second = await app.inject('PUT', `/api/requests/${request.id}/assignee`, { approver: 'Omar', manager: 'Dana' });
  assert.equal(second.body.assignee, 'Omar');
  assert.match(second.body.history.at(-1).event, /Reassigned to Omar by Dana/);
});

test('unknown approvers, duplicates and decided requests are refused', async () => {
  const { app, request } = await setup();
  assert.equal((await app.inject('PUT', `/api/requests/${request.id}/assignee`, { approver: 'Nobody', manager: 'Dana' })).status, 400);
  assert.equal((await app.inject('POST', '/api/approvers', { name: 'priya' })).status, 409);
  app.store.collection('requests').update(request.id, { status: 'approved' });
  assert.equal((await app.inject('PUT', `/api/requests/${request.id}/assignee`, { approver: 'Omar', manager: 'Dana' })).status, 409);
});

test('only open requests are assignable', () => {
  assert.deepEqual(assignableRows([{ status: 'submitted' }, { status: 'approved' }, { status: 'assigned' }]).length, 2);
});
