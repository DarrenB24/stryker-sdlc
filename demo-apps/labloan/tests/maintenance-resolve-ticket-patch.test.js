import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession, hashPassword } from '../lib/accounts.js';

async function makeUser(store, role) {
  const passwordHash = await hashPassword('password123');
  const user = store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash,
    role,
  });
  const { cookie } = await startSession(store, user.id);
  const cookieHeader = cookie.split(';')[0];
  return { user, cookieHeader };
}

test('UR-011: PATCH /api/tickets/:id and /api/tickets/:id/status are registered', async () => {
  const app = await createApp();
  const patterns = app.router.routes
    .filter((r) => r.method === 'PATCH')
    .map((r) => r.pattern);
  assert.ok(patterns.includes('/api/tickets/:id'));
  assert.ok(patterns.includes('/api/tickets/:id/status'));
});

test('UR-011: PATCH /api/tickets/:id requires sign-in', async () => {
  const app = await createApp();
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'open' });
  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('UR-011/NFR-008: PATCH /api/tickets/:id forbids non-technician roles and audits access-denied', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'auditor');
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'open' });
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');
  const denied = app.store
    .collection('audit')
    .all({ entityType: 'user', action: 'access-denied' });
  assert.ok(denied.length >= 1);
});

test('UR-011: PATCH /api/tickets/:id requires newStatus field', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'open' });
  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, {}, { cookie: cookieHeader });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: newStatus');
});

test('UR-011: PATCH /api/tickets/:id returns 404 for unknown ticket', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const res = await app.inject(
    'PATCH',
    '/api/tickets/does-not-exist',
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Ticket not found');
});

test('UR-011: open->in_progress transition updates ticket, audits start-work, and returns item', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const item = app.store.collection('equipment').insert({ status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'open' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
  assert.equal(res.body.item.id, item.id);

  const entries = app.store
    .collection('audit')
    .all({ entityType: 'MaintenanceTicket', action: 'start-work' });
  const entry = entries.find((e) => e.entityId === ticket.id);
  assert.ok(entry, 'expected a start-work audit entry for this ticket');
  assert.deepEqual(entry.before, { status: 'open' });
  assert.deepEqual(entry.after, { status: 'in_progress' });
});

test('UR-011: in_progress->resolved restores item to available when calibration is not overdue', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const futureDate = new Date(Date.now() + 1000 * 60 * 60 * 24 * 30).toISOString();
  const item = app.store.collection('equipment').insert({
    status: 'out_of_service',
    calibrationDueDate: futureDate,
  });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'in_progress' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'available');

  const ticketEntries = app.store
    .collection('audit')
    .all({ entityType: 'MaintenanceTicket', action: 'resolve' });
  const ticketEntry = ticketEntries.find((e) => e.entityId === ticket.id);
  assert.ok(ticketEntry);
  assert.deepEqual(ticketEntry.before, { status: 'in_progress' });
  assert.deepEqual(ticketEntry.after, { status: 'resolved' });

  const equipEntries = app.store
    .collection('audit')
    .all({ entityType: 'Equipment', action: 'ticket-resolved' });
  const equipEntry = equipEntries.find((e) => e.entityId === item.id);
  assert.ok(equipEntry, 'expected an Equipment ticket-resolved audit entry');
  assert.deepEqual(equipEntry.before, { status: 'out_of_service' });
  assert.deepEqual(equipEntry.after, { status: 'available' });
});

test('UR-011: in_progress->resolved resolves the ticket but keeps item status when calibration is overdue', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const pastDate = new Date(Date.now() - 1000 * 60 * 60 * 24 * 30).toISOString();
  const item = app.store.collection('equipment').insert({
    status: 'out_of_service',
    calibrationDueDate: pastDate,
  });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'in_progress' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'out_of_service');

  const equipEntries = app.store
    .collection('audit')
    .all({ entityType: 'Equipment', action: 'ticket-resolved' });
  assert.equal(equipEntries.find((e) => e.entityId === item.id), undefined);
});

test('UR-011: in_progress->resolved does not re-audit or change an item already available', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const item = app.store.collection('equipment').insert({ status: 'available' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'in_progress' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'available');

  const equipEntries = app.store
    .collection('audit')
    .all({ entityType: 'Equipment', action: 'ticket-resolved' });
  assert.equal(equipEntries.find((e) => e.entityId === item.id), undefined);
});

test('UR-011: open->resolved is rejected as an invalid transition with no mutation', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'open' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
  const unchanged = app.store.collection('tickets').get(ticket.id);
  assert.equal(unchanged.status, 'open');
});

test('UR-011: resolved->anything is rejected as an invalid transition', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'resolved' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
  const unchanged = app.store.collection('tickets').get(ticket.id);
  assert.equal(unchanged.status, 'resolved');
});

test('UR-011: repeating the same status is rejected as an invalid transition', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'open' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'open' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('UR-011: PATCH /api/tickets/:id/status legacy alias performs the same transition', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const item = app.store.collection('equipment').insert({ status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'open' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}/status`,
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
  assert.equal(res.body.item.id, item.id);
});

test('UR-011: resolved tickets are never deleted and remain returned by GET /api/tickets?itemId=', async () => {
  const app = await createApp();
  const { cookieHeader } = await makeUser(app.store, 'technician');
  const item = app.store.collection('equipment').insert({ status: 'available' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'in_progress' });

  const patchRes = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie: cookieHeader }
  );
  assert.equal(patchRes.status, 200);

  const getRes = await app.inject(
    'GET',
    `/api/tickets?itemId=${item.id}`,
    undefined,
    { cookie: cookieHeader }
  );
  assert.equal(getRes.status, 200);
  const found = getRes.body.find((t) => t.id === ticket.id);
  assert.ok(found, 'resolved ticket should still be returned');
  assert.equal(found.status, 'resolved');
});
