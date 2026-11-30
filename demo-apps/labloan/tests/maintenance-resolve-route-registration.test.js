import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

function cookieHeader(cookie) {
  // startSession's cookie is a full Set-Cookie string (e.g. "sid=abc; HttpOnly; Path=/");
  // a request Cookie header only needs the name=value pair.
  return cookie.split(';')[0];
}

async function makeSignedInUser(app, role) {
  const passwordHash = await hashPassword('password123');
  const user = await app.store.collection('users').insert({
    email: `${role}-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash,
    role,
  });
  const { cookie } = await startSession(app.store, user.id);
  return { user, headers: { cookie: cookieHeader(cookie) } };
}

test('NFR-008: PATCH /api/tickets/:id stays registered and processes a valid transition', async () => {
  const app = await createApp();

  const hasRoute = app.router.routes.some(
    (r) => r.method === 'PATCH' && r.pattern === '/api/tickets/:id'
  );
  assert.equal(hasRoute, true);

  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-nfr-008',
    status: 'open',
  });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    headers
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
});

test('UR-011: PATCH /api/tickets/:id/status legacy alias is registered and behaves identically', async () => {
  const app = await createApp();

  const hasRoute = app.router.routes.some(
    (r) => r.method === 'PATCH' && r.pattern === '/api/tickets/:id/status'
  );
  assert.equal(hasRoute, true);

  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-legacy-alias',
    status: 'open',
  });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}/status`,
    { newStatus: 'in_progress' },
    headers
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
});

test('UR-011: PATCH /api/tickets/:id requires sign-in', async () => {
  const app = await createApp();
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-no-auth',
    status: 'open',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('UR-011: PATCH /api/tickets/:id refuses a non-technician role and records an access-denied audit entry', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'student');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-wrong-role',
    status: 'open',
  });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    headers
  );

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');

  const auditEntries = await app.store.collection('audit').all();
  const deniedEntry = auditEntries.find((entry) => entry.action === 'access-denied');
  assert.ok(deniedEntry, 'expected an access-denied audit entry to be recorded');
});

test('UR-011: PATCH /api/tickets/:id returns 400 when newStatus is missing', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-missing-status',
    status: 'open',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, {}, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: newStatus');
});

test('UR-011: PATCH /api/tickets/:id returns 400 when newStatus is blank', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-blank-status',
    status: 'open',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: '   ' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: newStatus');
});

test('UR-011: PATCH /api/tickets/:id returns 404 when the ticket does not exist', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');

  const res = await app.inject(
    'PATCH',
    '/api/tickets/does-not-exist',
    { newStatus: 'in_progress' },
    headers
  );

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Ticket not found');
});

test('UR-011: PATCH /api/tickets/:id rejects an invalid transition (resolved from open)', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-invalid-transition',
    status: 'open',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('UR-011: PATCH /api/tickets/:id rejects repeating the same transition', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-repeat-transition',
    status: 'in_progress',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('UR-011: PATCH /api/tickets/:id rejects a transition from an already-resolved ticket', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-already-resolved',
    status: 'resolved',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('UR-011: open->in_progress updates the ticket and writes a start-work audit entry', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-start-work',
    status: 'open',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');

  const auditEntries = await app.store.collection('audit').all();
  const startWorkEntry = auditEntries.find(
    (entry) => entry.entityType === 'MaintenanceTicket' && entry.entityId === ticket.id && entry.action === 'start-work'
  );
  assert.ok(startWorkEntry, 'expected a start-work audit entry for the ticket');
});

test('UR-011: in_progress->resolved updates the ticket and writes a resolve audit entry', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-resolve',
    status: 'in_progress',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');

  const auditEntries = await app.store.collection('audit').all();
  const resolveEntry = auditEntries.find(
    (entry) => entry.entityType === 'MaintenanceTicket' && entry.action === 'resolve'
  );
  assert.ok(resolveEntry, 'expected a resolve audit entry for the ticket');
});

test('UR-011: resolving a ticket restores an out-of-service item to available when calibration is not overdue', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const item = await app.store.collection('equipment').insert({
    status: 'out_of_service',
  });
  const ticket = await app.store.collection('tickets').insert({
    itemId: item.id,
    status: 'in_progress',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.item.id, item.id);
  assert.equal(res.body.item.status, 'available');

  const auditEntries = await app.store.collection('audit').all();
  const itemEntry = auditEntries.find(
    (entry) => entry.entityType === 'Equipment' && entry.entityId === item.id && entry.action === 'ticket-resolved'
  );
  assert.ok(itemEntry, 'expected a ticket-resolved audit entry for the equipment item');
});

test('UR-011: resolving a ticket does not restore an item whose calibration is overdue', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const pastDate = new Date(Date.now() - 24 * 60 * 60 * 1000).toISOString();
  const item = await app.store.collection('equipment').insert({
    status: 'out_of_service',
    calibrationDueDate: pastDate,
  });
  const ticket = await app.store.collection('tickets').insert({
    itemId: item.id,
    status: 'in_progress',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.notEqual(res.body.item.status, 'available');

  const auditEntries = await app.store.collection('audit').all();
  const itemEntry = auditEntries.find(
    (entry) => entry.entityType === 'Equipment' && entry.entityId === item.id && entry.action === 'ticket-resolved'
  );
  assert.equal(itemEntry, undefined);
});

test('UR-011: resolving a ticket whose item no longer exists still resolves without an item audit entry', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const ticket = await app.store.collection('tickets').insert({
    itemId: 'item-does-not-exist',
    status: 'in_progress',
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item, undefined);
});

test('GET /api/tickets?itemId=<id>: requires sign-in', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/tickets?itemId=some-item');
  assert.equal(res.status, 401);
});

test('GET /api/tickets?itemId=<id>: returns tickets for the item with a reportedByEmail field', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const itemId = 'item-get-tickets';
  const ticket = await app.store.collection('tickets').insert({
    itemId,
    status: 'open',
  });
  await app.store.collection('tickets').insert({
    itemId: 'some-other-item',
    status: 'open',
  });

  const res = await app.inject('GET', `/api/tickets?itemId=${itemId}`, undefined, headers);

  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body));
  const found = res.body.find((t) => t.id === ticket.id);
  assert.ok(found, 'expected the ticket for the requested itemId to be returned');
  assert.equal(typeof found.reportedByEmail, 'string');
  assert.ok(res.body.every((t) => t.itemId === itemId));
});

test('GET /api/tickets?itemId=<id>: reportedByEmail is an empty string when no reporting user is linked', async () => {
  const app = await createApp();
  const { headers } = await makeSignedInUser(app, 'technician');
  const itemId = 'item-no-reporter';
  await app.store.collection('tickets').insert({
    itemId,
    status: 'open',
  });

  const res = await app.inject('GET', `/api/tickets?itemId=${itemId}`, undefined, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body[0].reportedByEmail, '');
});
