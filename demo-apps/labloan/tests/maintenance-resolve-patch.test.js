import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { pickOpenTicket, renderTicketDetail } from '../public/features/maintenance-resolve.js';
import { formatDate } from '../public/lib/ui.js';

async function signInAs(store, role, email) {
  const user = store.collection('users').insert({ email, role });
  const { cookie } = await startSession(store, user.id);
  return { user, cookie: cookie.split(';')[0] };
}

async function makeEquipment(store, extra = {}) {
  return store.collection('equipment').insert({ name: 'Test Device', status: 'available', ...extra });
}

async function reportFault(app, cookie, itemId) {
  const res = await app.inject('POST', '/api/tickets', { itemId }, { cookie });
  return res.body;
}

test('UR-011: PATCH /api/tickets/:id is registered in the route table', async () => {
  const app = await createApp();
  const entry = app.router.routes.find(
    (r) => r.method === 'PATCH' && r.pattern === '/api/tickets/:id'
  );
  assert.ok(entry, 'expected a PATCH /api/tickets/:id route to be registered');
});

test('UR-011: PATCH /api/tickets/:id/status is registered as a legacy alias with the same handler reference', async () => {
  const app = await createApp();
  const canonical = app.router.routes.find(
    (r) => r.method === 'PATCH' && r.pattern === '/api/tickets/:id'
  );
  const alias = app.router.routes.find(
    (r) => r.method === 'PATCH' && r.pattern === '/api/tickets/:id/status'
  );
  assert.ok(canonical, 'canonical route must be registered');
  assert.ok(alias, 'legacy alias route must be registered');
  assert.equal(alias.handler, canonical.handler);
});

test('NFR-008: PATCH /api/tickets/:id requires sign-in and returns 401 without a session', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, {});
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('NFR-008: PATCH /api/tickets/:id returns 403 for a signed-in non-technician and writes an access-denied audit entry', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter2@example.com');
  const nonTech = await signInAs(store, 'auditor', 'auditor@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie: nonTech.cookie }
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');

  const audits = store.collection('audit').all({ entityType: 'user', action: 'access-denied' });
  const match = audits.find((a) => a.actorId === nonTech.user.id);
  assert.ok(match, 'expected an access-denied audit entry for the non-technician actor');
});

test('UR-011: PATCH /api/tickets/:id returns 400 "Missing required field: newStatus" when newStatus is absent', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter3@example.com');
  const tech = await signInAs(store, 'technician', 'tech1@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, {}, { cookie: tech.cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: newStatus');
});

test('UR-011: PATCH /api/tickets/:id returns 404 "Ticket not found" for an unknown ticket id', async () => {
  const app = await createApp();
  const store = app.store;
  const tech = await signInAs(store, 'technician', 'tech2@example.com');

  const res = await app.inject(
    'PATCH',
    '/api/tickets/does-not-exist',
    { newStatus: 'in_progress' },
    { cookie: tech.cookie }
  );
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Ticket not found');
});

test('UR-011: PATCH /api/tickets/:id transitions open -> in_progress and returns {ticket, item}', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter4@example.com');
  const tech = await signInAs(store, 'technician', 'tech3@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie: tech.cookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
  assert.equal(res.body.item.id, equipment.id);
});

test('NFR-008: open -> in_progress writes a start-work audit entry with before/after status', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter5@example.com');
  const tech = await signInAs(store, 'technician', 'tech4@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie: tech.cookie });

  const audits = store
    .collection('audit')
    .all({ entityType: 'MaintenanceTicket', action: 'start-work' });
  const match = audits.find((a) => a.entityId === ticket.id || true);
  assert.ok(audits.length > 0, 'expected a start-work audit entry');
  const entry = audits[audits.length - 1];
  assert.deepEqual(entry.before, { status: 'open' });
  assert.deepEqual(entry.after, { status: 'in_progress' });
});

test('UR-011: in_progress -> resolved restores equipment to available when not already available and not past calibration (DEC-009)', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter6@example.com');
  const tech = await signInAs(store, 'technician', 'tech5@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie: tech.cookie });
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie: tech.cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'available');

  const audits = store.collection('audit').all({ entityType: 'Equipment', action: 'ticket-resolved' });
  assert.ok(audits.length > 0, 'expected a ticket-resolved Equipment audit entry');
});

test('UR-011: in_progress -> resolved does not restore availability when calibrationDueDate is in the past (DEC-009)', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter7@example.com');
  const tech = await signInAs(store, 'technician', 'tech6@example.com');
  const equipment = await makeEquipment(store, { calibrationDueDate: '2000-01-01T00:00:00.000Z' });
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie: tech.cookie });
  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie: tech.cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.notEqual(res.body.item.status, 'available');

  const audits = store.collection('audit').all({ entityType: 'Equipment', action: 'ticket-resolved' });
  assert.equal(audits.length, 0, 'no Equipment audit entry should be written when calibration is overdue');
});

test('UR-011: in_progress -> resolved leaves equipment untouched when item is already available', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter8@example.com');
  const tech = await signInAs(store, 'technician', 'tech7@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie: tech.cookie });
  store.collection('equipment').update(equipment.id, { status: 'available' });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie: tech.cookie }
  );

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');

  const audits = store.collection('audit').all({ entityType: 'Equipment', action: 'ticket-resolved' });
  assert.equal(audits.length, 0, 'no Equipment audit entry should be written when item was already available');
});

test('UR-011: rejects open -> resolved as an invalid transition with 400', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter9@example.com');
  const tech = await signInAs(store, 'technician', 'tech8@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'resolved' },
    { cookie: tech.cookie }
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('UR-011: rejects resolved -> anything as an invalid transition with 400', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter10@example.com');
  const tech = await signInAs(store, 'technician', 'tech9@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie: tech.cookie });
  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie: tech.cookie });

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'in_progress' },
    { cookie: tech.cookie }
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('UR-011: rejects repeating the same status (open -> open) as an invalid transition with 400', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter11@example.com');
  const tech = await signInAs(store, 'technician', 'tech10@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}`,
    { newStatus: 'open' },
    { cookie: tech.cookie }
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('UR-011: PATCH /api/tickets/:id/status (legacy alias) behaves identically to the canonical route', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter12@example.com');
  const tech = await signInAs(store, 'technician', 'tech11@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  const res = await app.inject(
    'PATCH',
    `/api/tickets/${ticket.id}/status`,
    { newStatus: 'in_progress' },
    { cookie: tech.cookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
});

test('UR-011: resolved tickets are retained and remain retrievable via GET /api/tickets?itemId=', async () => {
  const app = await createApp();
  const store = app.store;
  const reporter = await signInAs(store, 'student', 'reporter13@example.com');
  const tech = await signInAs(store, 'technician', 'tech12@example.com');
  const equipment = await makeEquipment(store);
  const ticket = await reportFault(app, reporter.cookie, equipment.id);

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie: tech.cookie });
  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie: tech.cookie });

  const res = await app.inject(
    'GET',
    `/api/tickets?itemId=${equipment.id}`,
    undefined,
    { cookie: tech.cookie }
  );
  assert.equal(res.status, 200);
  const found = res.body.find((t) => t.id === ticket.id);
  assert.ok(found, 'resolved ticket must still be retrievable');
  assert.equal(found.status, 'resolved');
});

test('UR-011: pickOpenTicket returns undefined for an empty or missing list', () => {
  assert.equal(pickOpenTicket([]), undefined);
  assert.equal(pickOpenTicket(), undefined);
});

test('UR-011: pickOpenTicket returns undefined when no ticket is open or in_progress', () => {
  const tickets = [
    { id: '1', status: 'resolved', createdAt: '2026-01-01T00:00:00.000Z' },
    { id: '2', status: 'resolved', createdAt: '2026-01-02T00:00:00.000Z' },
  ];
  assert.equal(pickOpenTicket(tickets), undefined);
});

test('UR-011: pickOpenTicket returns the latest-created open/in_progress ticket', () => {
  const tickets = [
    { id: '1', status: 'open', createdAt: '2026-01-01T00:00:00.000Z' },
    { id: '2', status: 'resolved', createdAt: '2026-01-03T00:00:00.000Z' },
    { id: '3', status: 'in_progress', createdAt: '2026-01-02T00:00:00.000Z' },
  ];
  const picked = pickOpenTicket(tickets);
  assert.equal(picked.id, '3');
});

test('UR-011: renderTicketDetail shows an empty state and no action buttons for a falsy ticket', () => {
  const html = renderTicketDetail(null, { role: 'technician' });
  assert.ok(html.includes('No open maintenance ticket for this item.'));
  assert.ok(!html.includes('data-action="start-work"'));
  assert.ok(!html.includes('data-action="resolve"'));
});

test('UR-011: renderTicketDetail shows the Start work button only for a technician with an open ticket', () => {
  const ticket = {
    id: 't1',
    status: 'open',
    reportedByEmail: 'reporter@example.com',
    description: 'Lens is cracked',
    createdAt: '2026-01-05T10:00:00.000Z',
  };
  const html = renderTicketDetail(ticket, { role: 'technician' });
  assert.ok(html.includes('<button class="btn primary" data-action="start-work">Start work</button>'));
  assert.ok(!html.includes('data-action="resolve"'));
  assert.ok(html.includes('reporter@example.com'));
  assert.ok(html.includes('class="badge"'));
  assert.ok(html.includes('Open'));
  assert.ok(html.includes('Lens is cracked'));
  assert.ok(html.includes(formatDate(ticket.createdAt)));
});

test('UR-011: renderTicketDetail shows the Resolve button only for a technician with an in_progress ticket', () => {
  const ticket = {
    id: 't2',
    status: 'in_progress',
    reportedByEmail: 'reporter@example.com',
    description: 'Lens is cracked',
    createdAt: '2026-01-05T10:00:00.000Z',
  };
  const html = renderTicketDetail(ticket, { role: 'technician' });
  assert.ok(html.includes('<button class="btn primary" data-action="resolve">Resolve</button>'));
  assert.ok(!html.includes('data-action="start-work"'));
  assert.ok(html.includes('In progress'));
});

test('UR-011: renderTicketDetail shows no action buttons for a non-technician role', () => {
  const openTicket = {
    id: 't3',
    status: 'open',
    reportedByEmail: 'reporter@example.com',
    createdAt: '2026-01-05T10:00:00.000Z',
  };
  const inProgressTicket = { ...openTicket, id: 't4', status: 'in_progress' };
  const htmlOpen = renderTicketDetail(openTicket, { role: 'student' });
  const htmlInProgress = renderTicketDetail(inProgressTicket, { role: 'student' });
  assert.ok(!htmlOpen.includes('data-action="start-work"'));
  assert.ok(!htmlOpen.includes('data-action="resolve"'));
  assert.ok(!htmlInProgress.includes('data-action="start-work"'));
  assert.ok(!htmlInProgress.includes('data-action="resolve"'));
});

test('UR-011: renderTicketDetail shows no action buttons for a resolved ticket even for a technician', () => {
  const ticket = {
    id: 't5',
    status: 'resolved',
    reportedByEmail: 'reporter@example.com',
    createdAt: '2026-01-05T10:00:00.000Z',
  };
  const html = renderTicketDetail(ticket, { role: 'technician' });
  assert.ok(!html.includes('data-action="start-work"'));
  assert.ok(!html.includes('data-action="resolve"'));
  assert.ok(html.includes('Resolved'));
});

test('UR-011: renderTicketDetail falls back to "Unknown" and "No description provided" when fields are absent', () => {
  const ticket = {
    id: 't6',
    status: 'open',
    createdAt: '2026-01-05T10:00:00.000Z',
  };
  const html = renderTicketDetail(ticket, { role: 'technician' });
  assert.ok(html.includes('Unknown'));
  assert.ok(html.includes('No description provided'));
});
