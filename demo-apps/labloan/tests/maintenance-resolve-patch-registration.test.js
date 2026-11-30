import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';

async function signInAs(store, role) {
  const user = store.collection('users').insert({
    email: `${role}-${Math.random().toString(36).slice(2)}@example.com`,
    role,
    passwordHash: 'test-hash',
  });
  const { cookie } = await startSession(store, user.id);
  const match = cookie.match(/sid=[^;]+/);
  return { user, cookieHeader: match[0] };
}

test('UR-011 router registers PATCH /api/tickets/:id in the route table', async () => {
  const app = await createApp();
  const match = app.router.routes.find(r => r.method === 'PATCH' && r.pattern === '/api/tickets/:id');
  assert.ok(match, 'PATCH /api/tickets/:id must be registered');
});

test('UR-011 router keeps the legacy PATCH /api/tickets/:id/status alias registered', async () => {
  const app = await createApp();
  const match = app.router.routes.find(r => r.method === 'PATCH' && r.pattern === '/api/tickets/:id/status');
  assert.ok(match, 'legacy PATCH /api/tickets/:id/status alias must remain registered');
});

test('UR-011 PATCH /api/tickets/:id is registered before the legacy /api/tickets/:id/status alias', async () => {
  const app = await createApp();
  const patchTicketRoutes = app.router.routes.filter(
    r => r.method === 'PATCH' && r.pattern.startsWith('/api/tickets')
  );
  const mainIndex = patchTicketRoutes.findIndex(r => r.pattern === '/api/tickets/:id');
  const legacyIndex = patchTicketRoutes.findIndex(r => r.pattern === '/api/tickets/:id/status');
  assert.ok(mainIndex !== -1, 'PATCH /api/tickets/:id must be registered');
  assert.ok(legacyIndex !== -1, 'legacy PATCH /api/tickets/:id/status alias must remain registered');
  assert.ok(mainIndex < legacyIndex, 'PATCH /api/tickets/:id must be registered ahead of the legacy alias');
});

test('UR-011 PATCH /api/tickets/:id is reachable and requires sign-in (401, not a router 404)', async () => {
  const app = await createApp();
  const res = await app.inject('PATCH', '/api/tickets/some-id', { newStatus: 'in_progress' });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('UR-011 legacy PATCH /api/tickets/:id/status is reachable and requires sign-in (401, not a router 404)', async () => {
  const app = await createApp();
  const res = await app.inject('PATCH', '/api/tickets/some-id/status', { newStatus: 'in_progress' });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('UR-011 PATCH /api/tickets/:id rejects a signed-in non-technician with 403', async () => {
  const app = await createApp();
  const { cookieHeader } = await signInAs(app.store, 'auditor');
  const res = await app.inject(
    'PATCH',
    '/api/tickets/some-id',
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');
});

test('UR-011 PATCH /api/tickets/:id returns 404 for a nonexistent ticket', async () => {
  const app = await createApp();
  const { cookieHeader } = await signInAs(app.store, 'technician');
  const res = await app.inject(
    'PATCH',
    '/api/tickets/does-not-exist',
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Ticket not found');
});

test('UR-011 PATCH /api/tickets/:id returns 400 when newStatus is missing', async () => {
  const app = await createApp();
  const { cookieHeader } = await signInAs(app.store, 'technician');
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'open' });
  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, {}, { cookie: cookieHeader });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: newStatus');
});

test('UR-011 PATCH /api/tickets/:id rejects an out-of-order transition with 400', async () => {
  const app = await createApp();
  const { cookieHeader } = await signInAs(app.store, 'technician');
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'resolved' });
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('UR-011 PATCH /api/tickets/:id moves a ticket from open to in_progress and audits start-work', async () => {
  const app = await createApp();
  const { cookieHeader } = await signInAs(app.store, 'technician');
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'open' });
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
  assert.ok('item' in res.body);

  const auditEntries = app.store.collection('audit').all({ action: 'start-work' });
  const entry = auditEntries.find(a => a.entityId === ticket.id);
  assert.ok(entry, 'expected an audit entry for the start-work action');
  assert.equal(entry.entityType, 'MaintenanceTicket');
});

test('UR-011 legacy PATCH /api/tickets/:id/status shares the same handler as PATCH /api/tickets/:id', async () => {
  const app = await createApp();
  const { cookieHeader } = await signInAs(app.store, 'technician');
  const ticket = app.store.collection('tickets').insert({ itemId: 'item-x', status: 'open' });
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}/status`,
    { newStatus: 'in_progress' },
    { cookie: cookieHeader }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
});
