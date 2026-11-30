import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import * as accounts from '../lib/accounts.js';

async function createUser(store, { email, role }) {
  const passwordHash = await accounts.hashPassword('TestPass123!');
  const user = store.collection('users').insert({
    email,
    passwordHash,
    role,
  });
  const { token } = await accounts.startSession(store, user.id);
  return { user, cookie: `sid=${token}` };
}

test('NFR-008: PATCH /api/tickets/:id/status finds a ticket reported through fault reporting and stored in the shared tickets collection', async () => {
  const app = await createApp();
  const technician = await createUser(app.store, { email: 'tech@example.com', role: 'technician' });
  const researcher = await createUser(app.store, { email: 'researcher@example.com', role: 'researcher' });

  const ticket = app.store.collection('tickets').insert({
    itemId: 'item-1',
    reportedBy: researcher.user.id,
    status: 'open',
    description: 'Fault reported during a scan',
  });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}/status`,
    { newStatus: 'in_progress' },
    { cookie: technician.cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.id, ticket.id);
  assert.equal(res.body.ticket.status, 'in_progress');
});

test('FR-020: given an Open ticket, when a technician moves it to In progress, then the ticket status becomes In progress', async () => {
  const app = await createApp();
  const technician = await createUser(app.store, { email: 'tech2@example.com', role: 'technician' });
  const researcher = await createUser(app.store, { email: 'researcher2@example.com', role: 'researcher' });

  const ticket = app.store.collection('tickets').insert({
    itemId: 'item-2',
    reportedBy: researcher.user.id,
    status: 'open',
    description: 'Noise from the centrifuge',
  });
  assert.equal(ticket.status, 'open');

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}/status`,
    { newStatus: 'in_progress' },
    { cookie: technician.cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');

  const stored = app.store.collection('tickets').get(ticket.id);
  assert.equal(stored.status, 'in_progress');
});

test('NFR-008: a ticket reported through fault reporting is reachable by GET /api/tickets?itemId= for its item', async () => {
  const app = await createApp();
  const researcher = await createUser(app.store, { email: 'researcher3@example.com', role: 'researcher' });

  const ticket = app.store.collection('tickets').insert({
    itemId: 'item-3',
    reportedBy: researcher.user.id,
    status: 'open',
    description: 'Leaking valve',
  });

  const res = await app.inject('GET', '/api/tickets?itemId=item-3', undefined, {
    cookie: researcher.cookie,
  });

  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body));
  const found = res.body.find((t) => t.id === ticket.id);
  assert.ok(found, 'ticket opened via fault reporting should be returned for its item');
  assert.equal(found.reportedByEmail, 'researcher3@example.com');
});

test('UR-011: PATCH /api/tickets/:id/status still returns 404 Ticket not found for an id that is not in the shared store', async () => {
  const app = await createApp();
  const technician = await createUser(app.store, { email: 'tech3@example.com', role: 'technician' });

  const res = await app.inject(
    'PATCH',
    '/api/tickets/does-not-exist/status',
    { newStatus: 'in_progress' },
    { cookie: technician.cookie }
  );

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Ticket not found');
});
