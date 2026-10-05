import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { validateDecision } from '../routes/approvals.js';

async function assigned() {
  const app = await createApp();
  const request = app.store.collection('requests').insert({ title: 'Travel', requester: 'Kim', priority: 'medium', status: 'assigned', assignee: 'Priya', history: [] });
  return { app, request };
}

test('the assigned approver sees the request in their queue and approves it', async () => {
  const { app, request } = await assigned();
  assert.equal((await app.inject('GET', '/api/approvals?approver=Priya')).body.length, 1);
  const res = await app.inject('POST', `/api/requests/${request.id}/decision`, { approver: 'Priya', decision: 'approved' });
  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'approved');
  assert.equal((await app.inject('GET', '/api/approvals?approver=Priya')).body.length, 0);
});

test('rejecting needs a reason, and only the assignee may decide once', async () => {
  const { app, request } = await assigned();
  assert.equal((await app.inject('POST', `/api/requests/${request.id}/decision`, { approver: 'Priya', decision: 'rejected' })).status, 400);
  assert.equal((await app.inject('POST', `/api/requests/${request.id}/decision`, { approver: 'Omar', decision: 'approved' })).status, 403);
  const rejected = await app.inject('POST', `/api/requests/${request.id}/decision`, { approver: 'Priya', decision: 'rejected', reason: 'Over budget' });
  assert.equal(rejected.body.decisionReason, 'Over budget');
  assert.equal((await app.inject('POST', `/api/requests/${request.id}/decision`, { approver: 'Priya', decision: 'approved' })).status, 409);
});

test('decision validation', () => {
  assert.throws(() => validateDecision({ approver: 'A', decision: 'maybe' }), /decision must be/);
  assert.equal(validateDecision({ approver: 'A', decision: 'approved' }).reason, '');
});
