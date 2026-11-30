import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

async function makeUser(store, email, role) {
  const user = store.collection('users').insert({
    email,
    passwordHash: hashPassword('pw123456'),
    role,
  });
  const { cookie } = await startSession(store, user.id);
  return { user, cookie };
}

test('UR-011 PATCH /api/tickets/:id is registered and reachable', async () => {
  const app = await createApp();
  const res = await app.inject('PATCH', '/api/tickets/some-id', { newStatus: 'in_progress' });
  assert.notEqual(res.status, 404);
});

test('UR-011 router registers PATCH /api/tickets/:id in the route table', async () => {
  const app = await createApp();
  const route = app.router.routes.find(
    (r) => r.method === 'PATCH' && r.pattern === '/api/tickets/:id'
  );
  assert.ok(route);
});

test('UR-011 router registers legacy alias PATCH /api/tickets/:id/status with the same handler', async () => {
  const app = await createApp();
  const canonical = app.router.routes.find(
    (r) => r.method === 'PATCH' && r.pattern === '/api/tickets/:id'
  );
  const alias = app.router.routes.find(
    (r) => r.method === 'PATCH' && r.pattern === '/api/tickets/:id/status'
  );
  assert.ok(canonical);
  assert.ok(alias);
  assert.equal(alias.handler, canonical.handler);
});

test('NFR-008 PATCH /api/tickets/:id requires sign-in', async () => {
  const app = await createApp();
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'open' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('NFR-008 PATCH /api/tickets/:id forbids non-technician roles', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'auditor1@example.com', 'auditor');
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'open' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie }
  );

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');
  const audits = app.store.collection('audit').all({});
  assert.ok(audits.some((a) => a.entityType === 'user' && a.action === 'access-denied'));
});

test('UR-011 PATCH /api/tickets/:id returns 404 for an unknown ticket', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech1@example.com', 'technician');

  const res = await app.inject('PATCH', '/api/tickets/does-not-exist', { newStatus: 'in_progress' }, { cookie });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Ticket not found');
});

test('UR-011 PATCH /api/tickets/:id requires the newStatus field', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech2@example.com', 'technician');
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'open' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, {}, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: newStatus');
});

test('UR-011 PATCH /api/tickets/:id transitions open to in_progress and leaves the item unchanged', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech3@example.com', 'technician');
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'open' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
  assert.equal(res.body.item.id, item.id);
  assert.equal(res.body.item.status, 'out_of_service');

  const audits = app.store.collection('audit').all({});
  assert.ok(
    audits.some(
      (a) => a.entityType === 'MaintenanceTicket' && a.action === 'start-work' && a.entityId === ticket.id
    )
  );
});

test('UR-011 PATCH /api/tickets/:id/status (legacy alias) transitions open to in_progress', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech4@example.com', 'technician');
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'open' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}/status`,
    { newStatus: 'in_progress' },
    { cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
});

test('UR-011 PATCH /api/tickets/:id transitions in_progress to resolved and restores item availability', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech5@example.com', 'technician');
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'in_progress' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'available');

  const audits = app.store.collection('audit').all({});
  assert.ok(
    audits.some(
      (a) => a.entityType === 'MaintenanceTicket' && a.action === 'resolve' && a.entityId === ticket.id
    )
  );
  assert.ok(audits.some((a) => a.entityType === 'Equipment' && a.action === 'ticket-resolved'));
});

test('DEC-009 resolving a ticket does not change item status if it is already available', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech6@example.com', 'technician');
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'available' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'in_progress' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'available');

  const audits = app.store.collection('audit').all({});
  assert.ok(
    !audits.some((a) => a.entityType === 'Equipment' && a.action === 'ticket-resolved' && a.entityId === item.id)
  );
});

test('DEC-009 resolving a ticket does not restore availability when calibration is overdue', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech7@example.com', 'technician');
  const item = app.store.collection('equipment').insert({
    name: 'Scope',
    status: 'out_of_service',
    calibrationDueDate: new Date(Date.now() - 24 * 60 * 60 * 1000).toISOString(),
  });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'in_progress' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'out_of_service');
});

test('UR-011 PATCH /api/tickets/:id rejects an open to resolved transition', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech8@example.com', 'technician');
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'open' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');

  const stored = app.store.collection('tickets').get(ticket.id);
  assert.equal(stored.status, 'open');
});

test('UR-011 PATCH /api/tickets/:id rejects repeating the same status', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech9@example.com', 'technician');
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'out_of_service' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'open' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'open' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('UR-011 PATCH /api/tickets/:id rejects any transition from resolved', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, 'tech10@example.com', 'technician');
  const item = app.store.collection('equipment').insert({ name: 'Scope', status: 'available' });
  const ticket = app.store.collection('tickets').insert({ itemId: item.id, status: 'resolved' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');

  const stored = app.store.collection('tickets').get(ticket.id);
  assert.equal(stored.status, 'resolved');
});
