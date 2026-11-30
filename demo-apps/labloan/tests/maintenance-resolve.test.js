import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { pickOpenTicket, renderTicketDetail } from '../public/features/maintenance-resolve.js';
import { formatDate } from '../public/lib/ui.js';

const FUTURE_DATE = new Date(Date.now() + 365 * 24 * 60 * 60 * 1000).toISOString();
const PAST_DATE = new Date(Date.now() - 365 * 24 * 60 * 60 * 1000).toISOString();

async function setup(app, { role = 'technician', itemStatus = 'out_of_service', calibrationDueDate = FUTURE_DATE, ticketStatus = 'open' } = {}) {
  const user = app.store.collection('users').insert({
    email: `${role}@example.com`,
    passwordHash: 'x',
    role,
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });
  const item = app.store.collection('equipment').insert({
    name: 'Microscope',
    status: itemStatus,
    calibrationDueDate,
  });
  const ticket = app.store.collection('tickets').insert({
    itemId: item.id,
    reportedBy: user.id,
    status: ticketStatus,
    description: 'Lens is cracked',
  });
  const { token } = startSession(app.store, user.id);
  return { user, item, ticket, cookie: `sid=${token}` };
}

test('UR-011 PATCH /api/tickets/:id is registered and reachable', async () => {
  const app = await createApp();
  const { ticket, cookie } = await setup(app, { ticketStatus: 'open' });

  const res = await app.inject('PATCH', '/api/tickets/' + ticket.id, { newStatus: 'in_progress' }, { cookie });

  assert.notEqual(res.status, 404);
});

// UR-011/NFR-008: a structural check on the route table itself, so a future regression that
// silently drops this registration is caught even if another route swallows the request first.
test('UR-011 router registers PATCH /api/tickets/:id in the route table', async () => {
  const app = await createApp();
  const match = app.router.routes.find(r => r.method === 'PATCH' && r.pattern === '/api/tickets/:id');
  assert.ok(match, 'PATCH /api/tickets/:id must be registered');
});

test('FR-020 moves an Open ticket to In progress', async () => {
  const app = await createApp();
  const { ticket, item, cookie } = await setup(app, { ticketStatus: 'open' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'in_progress');
  assert.equal(res.body.item.id, item.id);
  assert.equal(app.store.collection('tickets').get(ticket.id).status, 'in_progress');
});

test('FR-020 resolves an In progress ticket and restores the item to Available when calibration is not overdue', async () => {
  const app = await createApp();
  const { ticket, item, cookie } = await setup(app, {
    ticketStatus: 'in_progress',
    itemStatus: 'out_of_service',
    calibrationDueDate: FUTURE_DATE,
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'available');
  assert.equal(app.store.collection('equipment').get(item.id).status, 'available');
});

test('FR-020 resolves an In progress ticket but keeps the item Out of service when calibration is overdue', async () => {
  const app = await createApp();
  const { ticket, item, cookie } = await setup(app, {
    ticketStatus: 'in_progress',
    itemStatus: 'out_of_service',
    calibrationDueDate: PAST_DATE,
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.ticket.status, 'resolved');
  assert.equal(res.body.item.status, 'out_of_service');
  assert.equal(app.store.collection('equipment').get(item.id).status, 'out_of_service');
});

test('FR-020 refuses moving a ticket directly from Open to Resolved', async () => {
  const app = await createApp();
  const { ticket, cookie } = await setup(app, { ticketStatus: 'open' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
  assert.equal(app.store.collection('tickets').get(ticket.id).status, 'open');
});

test('FR-020 refuses re-resolving a Resolved ticket', async () => {
  const app = await createApp();
  const { ticket, cookie } = await setup(app, { ticketStatus: 'resolved' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('FR-020 refuses repeating the same status', async () => {
  const app = await createApp();
  const { ticket, cookie } = await setup(app, { ticketStatus: 'in_progress' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'A ticket must move Open to In progress to Resolved in order');
});

test('FR-020 refuses a user who is not a technician from changing ticket status', async () => {
  const app = await createApp();
  const { ticket, cookie } = await setup(app, { role: 'researcher', ticketStatus: 'open' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Not allowed for your role');
  assert.equal(app.store.collection('tickets').get(ticket.id).status, 'open');
  const auditEntries = app.store.collection('audit').all({ action: 'access-denied' });
  assert.equal(auditEntries.length, 1);
});

test('FR-020 returns 404 when the ticket does not exist', async () => {
  const app = await createApp();
  const { cookie } = await setup(app, { ticketStatus: 'open' });

  const res = await app.inject('PATCH', '/api/tickets/does-not-exist', { newStatus: 'in_progress' }, { cookie });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Ticket not found');
});

test('FR-020 returns 400 when newStatus is missing', async () => {
  const app = await createApp();
  const { ticket, cookie } = await setup(app, { ticketStatus: 'open' });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, {}, { cookie });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: newStatus');
});

test('FR-020 writes audit entries for the ticket status change on Start work', async () => {
  const app = await createApp();
  const { ticket, user, cookie } = await setup(app, { ticketStatus: 'open' });

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'in_progress' }, { cookie });

  const entries = app.store.collection('audit').all({ entityType: 'MaintenanceTicket', entityId: ticket.id, action: 'start-work' });
  assert.equal(entries.length, 1);
  assert.equal(entries[0].actorId, user.id);
});

test('FR-020 writes audit entries for the ticket and item status changes on Resolve', async () => {
  const app = await createApp();
  const { ticket, item, cookie } = await setup(app, {
    ticketStatus: 'in_progress',
    itemStatus: 'out_of_service',
    calibrationDueDate: FUTURE_DATE,
  });

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  const ticketEntries = app.store.collection('audit').all({ entityType: 'MaintenanceTicket', entityId: ticket.id, action: 'resolve' });
  assert.equal(ticketEntries.length, 1);
  const itemEntries = app.store.collection('audit').all({ entityType: 'Equipment', entityId: item.id, action: 'ticket-resolved' });
  assert.equal(itemEntries.length, 1);
});

test('FR-020 does not write an item audit entry or change item status when the item is already Available', async () => {
  const app = await createApp();
  const { ticket, item, cookie } = await setup(app, {
    ticketStatus: 'in_progress',
    itemStatus: 'available',
    calibrationDueDate: FUTURE_DATE,
  });

  const res = await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.item.status, 'available');
  const itemEntries = app.store.collection('audit').all({ entityType: 'Equipment', entityId: item.id, action: 'ticket-resolved' });
  assert.equal(itemEntries.length, 0);
});

test('FR-020 a resolved ticket remains retrievable and is never deleted', async () => {
  const app = await createApp();
  const { ticket, cookie } = await setup(app, { ticketStatus: 'in_progress' });

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  const stored = app.store.collection('tickets').get(ticket.id);
  assert.ok(stored);
  assert.equal(stored.status, 'resolved');
  const all = app.store.collection('tickets').all();
  assert.ok(all.some((t) => t.id === ticket.id));
});

test('FR-020 a resolved ticket remains retrievable indefinitely and is never hard-deleted', async () => {
  const app = await createApp();
  const { ticket, item, cookie } = await setup(app, { ticketStatus: 'in_progress' });

  await app.inject('PATCH', `/api/tickets/${ticket.id}`, { newStatus: 'resolved' }, { cookie });

  const listRes = await app.inject('GET', `/api/tickets?itemId=${item.id}`, undefined, { cookie });
  assert.equal(listRes.status, 200);
  const found = listRes.body.find((t) => t.id === ticket.id);
  assert.ok(found, 'resolved ticket should still be returned by the API');
  assert.equal(found.status, 'resolved');
});

// --- UI: pickOpenTicket ---

test('FR-020 pickOpenTicket returns the most recently created open or in_progress ticket', () => {
  const tickets = [
    { id: '1', status: 'resolved', createdAt: '2026-01-05T00:00:00.000Z' },
    { id: '2', status: 'open', createdAt: '2026-01-01T00:00:00.000Z' },
    { id: '3', status: 'in_progress', createdAt: '2026-01-03T00:00:00.000Z' },
  ];
  const picked = pickOpenTicket(tickets);
  assert.equal(picked.id, '3');
});

test('FR-020 pickOpenTicket returns undefined when no open or in_progress ticket exists', () => {
  const tickets = [
    { id: '1', status: 'resolved', createdAt: '2026-01-05T00:00:00.000Z' },
  ];
  assert.equal(pickOpenTicket(tickets), undefined);
});

test('FR-020 pickOpenTicket returns undefined for an empty or missing list', () => {
  assert.equal(pickOpenTicket([]), undefined);
  assert.equal(pickOpenTicket(), undefined);
});

// --- UI: renderTicketDetail ---

test('FR-020 renderTicketDetail shows an empty state and no action buttons when there is no ticket', () => {
  const out = renderTicketDetail(undefined, { role: 'technician' });
  assert.ok(out.includes('No open maintenance ticket for this item.'));
  assert.ok(!out.includes('data-action="start-work"'));
  assert.ok(!out.includes('data-action="resolve"'));
});

test('FR-020 renderTicketDetail shows reported by, status badge, description and reported date', () => {
  const ticket = {
    id: 't1',
    status: 'open',
    reportedByEmail: 'reporter@example.com',
    description: 'Lens is cracked',
    createdAt: '2026-01-01T12:00:00.000Z',
  };
  const out = renderTicketDetail(ticket, { role: 'researcher' });
  assert.ok(out.includes('reporter@example.com'));
  assert.ok(out.includes('class="badge"'));
  assert.ok(out.includes('Open'));
  assert.ok(out.includes('Lens is cracked'));
  assert.ok(out.includes(formatDate(ticket.createdAt)));
});

test('FR-020 renderTicketDetail falls back to Unknown and a default description when fields are missing', () => {
  const ticket = { id: 't1', status: 'open', createdAt: '2026-01-01T12:00:00.000Z' };
  const out = renderTicketDetail(ticket, { role: 'researcher' });
  assert.ok(out.includes('Unknown'));
  assert.ok(out.includes('No description provided'));
});

test('FR-020 renderTicketDetail shows a Start work button for a technician on an Open ticket', () => {
  const ticket = { id: 't1', status: 'open', description: 'x', createdAt: '2026-01-01T12:00:00.000Z' };
  const out = renderTicketDetail(ticket, { role: 'technician' });
  assert.ok(out.includes('<button class="btn primary" data-action="start-work">Start work</button>'));
  assert.ok(!out.includes('data-action="resolve"'));
});

test('FR-020 renderTicketDetail shows a Resolve button for a technician on an In progress ticket', () => {
  const ticket = { id: 't1', status: 'in_progress', description: 'x', createdAt: '2026-01-01T12:00:00.000Z' };
  const out = renderTicketDetail(ticket, { role: 'technician' });
  assert.ok(out.includes('<button class="btn primary" data-action="resolve">Resolve</button>'));
  assert.ok(!out.includes('data-action="start-work"'));
  assert.ok(out.includes('In progress'));
});

test('FR-020 renderTicketDetail shows no action buttons for a non-technician role', () => {
  const openTicket = { id: 't1', status: 'open', description: 'x', createdAt: '2026-01-01T12:00:00.000Z' };
  const inProgressTicket = { id: 't2', status: 'in_progress', description: 'x', createdAt: '2026-01-01T12:00:00.000Z' };

  const outOpen = renderTicketDetail(openTicket, { role: 'researcher' });
  const outInProgress = renderTicketDetail(inProgressTicket, { role: 'lab_manager' });

  assert.ok(!outOpen.includes('data-action="start-work"'));
  assert.ok(!outOpen.includes('data-action="resolve"'));
  assert.ok(!outInProgress.includes('data-action="start-work"'));
  assert.ok(!outInProgress.includes('data-action="resolve"'));
});

test('FR-020 renderTicketDetail shows no action buttons for a Resolved ticket even for a technician', () => {
  const ticket = { id: 't1', status: 'resolved', description: 'x', createdAt: '2026-01-01T12:00:00.000Z' };
  const out = renderTicketDetail(ticket, { role: 'technician' });
  assert.ok(!out.includes('data-action="start-work"'));
  assert.ok(!out.includes('data-action="resolve"'));
  assert.ok(out.includes('Resolved'));
});
