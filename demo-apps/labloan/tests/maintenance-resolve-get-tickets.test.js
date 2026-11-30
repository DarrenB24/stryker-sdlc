import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

test('UR-011 GET /api/tickets?itemId= requires a signed-in user', async () => {
  const app = await createApp();

  const res = await app.inject('GET', '/api/tickets?itemId=equip-1', undefined, {});

  assert.equal(res.status, 401);
});

test('UR-011 GET /api/tickets?itemId= requires the itemId query field', async () => {
  const app = await createApp();
  const users = app.store.collection('users');

  const user = users.insert({
    email: 'auditor@example.com',
    passwordHash: await hashPassword('password123'),
    role: 'auditor',
  });

  const { cookie } = await startSession(app.store, user.id);

  const res = await app.inject('GET', '/api/tickets', undefined, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: itemId');
});

test('UR-011 GET /api/tickets?itemId= returns tickets with reportedByEmail looked up from users', async () => {
  const app = await createApp();
  const users = app.store.collection('users');
  const tickets = app.store.collection('tickets');

  const reporter = users.insert({
    email: 'reporter@example.com',
    passwordHash: await hashPassword('password123'),
    role: 'auditor',
  });

  const viewer = users.insert({
    email: 'viewer@example.com',
    passwordHash: await hashPassword('password123'),
    role: 'technician',
  });

  const ticket = tickets.insert({
    itemId: 'equip-42',
    status: 'open',
    reportedBy: reporter.id,
  });

  tickets.insert({
    itemId: 'equip-other',
    status: 'open',
    reportedBy: reporter.id,
  });

  const { cookie } = await startSession(app.store, viewer.id);

  const res = await app.inject('GET', '/api/tickets?itemId=equip-42', undefined, { cookie });

  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body));
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].id, ticket.id);
  assert.equal(res.body[0].reportedByEmail, 'reporter@example.com');
});

test('UR-011 GET /api/tickets?itemId= returns an empty reportedByEmail when the reporter cannot be found', async () => {
  const app = await createApp();
  const users = app.store.collection('users');
  const tickets = app.store.collection('tickets');

  const viewer = users.insert({
    email: 'viewer2@example.com',
    passwordHash: await hashPassword('password123'),
    role: 'technician',
  });

  const ticket = tickets.insert({
    itemId: 'equip-99',
    status: 'open',
    reportedBy: 'does-not-exist',
  });

  const { cookie } = await startSession(app.store, viewer.id);

  const res = await app.inject('GET', '/api/tickets?itemId=equip-99', undefined, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].id, ticket.id);
  assert.equal(res.body[0].reportedByEmail, '');
});
