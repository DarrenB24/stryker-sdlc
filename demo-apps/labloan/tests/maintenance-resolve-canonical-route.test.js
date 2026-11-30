import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function signIn(app, role) {
  const user = app.store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    role,
    passwordHash: 'x',
  });
  const session = await startSession(app.store, user.id);
  const cookie = session.cookie.split(';')[0];
  return { user, cookie };
}

function makeTicket(app, overrides = {}) {
  const equipment = app.store.collection('equipment').insert({
    name: 'Centrifuge',
    status: 'out_of_service',
    calibrationDueDate: null,
    ...overrides.equipment,
  });
  const ticket = app.store.collection('tickets').insert({
    itemId: equipment.id,
    status: 'open',
    description: 'broken',
    ...overrides.ticket,
  });
  return { equipment, ticket };
}

test('UR-011 PATCH /api/tickets/:id is registered and requires sign-in', async () => {
  const app = await createApp();
  const { ticket } = makeTicket(app);
  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('UR-011 PATCH /api/tickets/:id rejects non-technician role and records access-denied audit', async () => {
  const app = await createApp();
  const { ticket } = makeTicket(app);
  const { user, cookie } = await signIn(app, 'auditor');
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie }
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');

  const audits = app.store.collection('audit').all();
  const entry = audits.find((a) => a.action === 'access-denied' && a.actorId === user.id);
  assert.ok(entry, 'expected an access-denied audit entry');
  assert.equal(entry.entityType, 'user');
});

test('UR-011 PATCH /api/tickets/:id returns 404 for an unknown ticket', async () => {
  const app = await createApp();
  const { cookie } = await signIn(app, 'technician');
  const res = await app.inject(
    'PATCH',
    '/api/tickets/does-not-exist',
    { newStatus: 'in_progress' },
    { cookie }
  );
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Ticket not found');
});

test('UR-011 PATCH /api/tickets/:id returns 400 when newStatus is missing', async () => {
  const app = await createApp();
  const { ticket } = makeTicket(app);
  const { cookie } = await signIn(app, 'technician');
  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, {}, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: newStatus');
});

test('UR-011 PATCH /api/tickets/:id moves an open ticket to in_progress and audits start-work', async () => {
  const app = await createApp();
  const { ticket } = makeTicket(app);
  const { user, cookie } = await signIn(app, 'technician');
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
  assert.ok(res.body.item);

  const audits = app.store.collection('audit').all();
  const entry = audits.find(
    (a) => a.action === 'start-work' && a.entityId === ticket.id && a.actorId === user.id
  );
  assert.ok(entry, 'expected a start-work audit entry');
  assert.equal(entry.entityType, 'MaintenanceTicket');
  assert.equal(entry.before.status, 'open');
  assert.equal(entry.after.status, 'in_progress');
});

test('UR-011 PATCH /api/tickets/:id resolves an in_progress ticket and restores equipment availability', async () => {
  const app = await createApp();
  const { equipment, ticket } = makeTicket(app, {
    ticket: { status: 'in_progress' },
    equipment: { status: 'out_of_service', calibrationDueDate: null },
  });
  const { cookie } = await signIn(app, 'technician');
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'available');

  const audits = app.store.collection('audit').all();
  const ticketAudit = audits.find((a) => a.action === 'resolve' && a.entityId === ticket.id);
  assert.ok(ticketAudit);
  assert.equal(ticketAudit.entityType, 'MaintenanceTicket');
  assert.equal(ticketAudit.before.status, 'in_progress');
  assert.equal(ticketAudit.after.status, 'resolved');

  const equipmentAudit = audits.find(
    (a) => a.action === 'ticket-resolved' && a.entityId === equipment.id
  );
  assert.ok(equipmentAudit);
  assert.equal(equipmentAudit.entityType, 'Equipment');
  assert.equal(equipmentAudit.before.status, 'out_of_service');
  assert.equal(equipmentAudit.after.status, 'available');
});

test('UR-011 PATCH /api/tickets/:id resolving does not restore availability when calibration is overdue', async () => {
  const app = await createApp();
  const { ticket } = makeTicket(app, {
    ticket: { status: 'in_progress' },
    equipment: { status: 'out_of_service', calibrationDueDate: '2000-01-01T00:00:00.000Z' },
  });
  const { cookie } = await signIn(app, 'technician');
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'out_of_service');

  const audits = app.store.collection('audit').all();
  const equipmentAudit = audits.find((a) => a.action === 'ticket-resolved');
  assert.equal(equipmentAudit, undefined);
});

test('UR-011 PATCH /api/tickets/:id rejects an invalid transition and makes no changes', async () => {
  const app = await createApp();
  const { ticket } = makeTicket(app, { ticket: { status: 'open' } });
  const { cookie } = await signIn(app, 'technician');
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie }
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');

  const stored = app.store.collection('tickets').get(ticket.id);
  assert.equal(stored.status, 'open');
});

test('UR-011 PATCH /api/tickets/:id behaves identically to PATCH /api/tickets/:id/status', async () => {
  const app = await createApp();
  const first = makeTicket(app);
  const second = makeTicket(app);
  const { cookie } = await signIn(app, 'technician');

  const viaCanonical = await app.inject(
    'PATCH',
    `/api/tickets/${first.ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie }
  );
  const viaLegacy = await app.inject(
    'PATCH',
    `/api/tickets/${second.ticket.id}/status`,
    { newStatus: 'in_progress' },
    { cookie }
  );

  assert.equal(viaCanonical.status, 200);
  assert.equal(viaLegacy.status, 200);
  assert.equal(viaCanonical.body.ticket.status, viaLegacy.body.ticket.status);
});
