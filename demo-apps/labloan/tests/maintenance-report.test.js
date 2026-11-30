import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import { renderReportFaultSection } from '../public/features/maintenance-report.js';

async function makeUser(store, { email, role }) {
  const user = store.collection('users').insert({
    email,
    role,
    passwordHash: hashPassword('password123'),
  });
  const { cookie } = await startSession(store, user.id);
  return { user, cookie };
}

test('FR-019: reporting a fault on an available item opens a ticket and sets status to out_of_service', async () => {
  const app = await createApp();
  const { user, cookie } = await makeUser(app.store, { email: 'researcher@example.com', role: 'researcher' });
  const item = app.store.collection('equipment').insert({ assetTag: 'EQ-001', status: 'available' });

  const res = await app.inject('POST', '/api/tickets', { itemId: item.id, description: 'Making a loud noise' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.itemId, item.id);
  assert.equal(res.body.status, 'open');
  assert.equal(res.body.reportedBy, user.id);
  assert.equal(res.body.description, 'Making a loud noise');

  const ticketsInStore = app.store.collection('tickets').all({ itemId: item.id });
  assert.equal(ticketsInStore.length, 1);
  assert.equal(ticketsInStore[0].status, 'open');
  assert.equal(ticketsInStore[0].reportedBy, user.id);

  const updatedItem = app.store.collection('equipment').get(item.id);
  assert.equal(updatedItem.status, 'out_of_service');

  const auditEntries = app.store.collection('audit').all();
  const ticketAuditEntries = auditEntries.filter((e) => e.entityType === 'tickets' && e.entityId === res.body.id);
  assert.equal(ticketAuditEntries.length, 1);

  const equipmentAuditEntries = auditEntries.filter((e) => e.entityType === 'Equipment' && e.entityId === item.id);
  assert.equal(equipmentAuditEntries.length, 1);
  assert.equal(equipmentAuditEntries[0].field, 'status');
  assert.equal(equipmentAuditEntries[0].oldValue, 'available');
  assert.equal(equipmentAuditEntries[0].newValue, 'out_of_service');
});

test('FR-019: reporting a fault on an item already out_of_service opens a new ticket without an additional Equipment audit entry', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, { email: 'auditor@example.com', role: 'auditor' });
  const item = app.store.collection('equipment').insert({ assetTag: 'EQ-002', status: 'out_of_service' });

  const res = await app.inject('POST', '/api/tickets', { itemId: item.id, description: 'Still broken' }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'open');

  const ticketsInStore = app.store.collection('tickets').all({ itemId: item.id });
  assert.equal(ticketsInStore.length, 1);

  const updatedItem = app.store.collection('equipment').get(item.id);
  assert.equal(updatedItem.status, 'out_of_service');

  const auditEntries = app.store.collection('audit').all();
  const ticketAuditEntries = auditEntries.filter((e) => e.entityType === 'tickets' && e.entityId === res.body.id);
  assert.equal(ticketAuditEntries.length, 1);

  const equipmentAuditEntries = auditEntries.filter((e) => e.entityType === 'Equipment' && e.entityId === item.id);
  assert.equal(equipmentAuditEntries.length, 0);
});

test('FR-019: reporting a fault with no description still opens the ticket successfully', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, { email: 'tech@example.com', role: 'technician' });
  const item = app.store.collection('equipment').insert({ assetTag: 'EQ-003', status: 'in_use' });

  const res = await app.inject('POST', '/api/tickets', { itemId: item.id }, { cookie });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'open');
  assert.equal(res.body.description, '');

  const updatedItem = app.store.collection('equipment').get(item.id);
  assert.equal(updatedItem.status, 'out_of_service');
});

test('FR-019: an unauthenticated request to report a fault is refused with 401', async () => {
  const app = await createApp();
  const item = app.store.collection('equipment').insert({ assetTag: 'EQ-004', status: 'available' });

  const res = await app.inject('POST', '/api/tickets', { itemId: item.id, description: 'Broken' }, {});

  assert.equal(res.status, 401);

  const ticketsInStore = app.store.collection('tickets').all();
  assert.equal(ticketsInStore.length, 0);

  const updatedItem = app.store.collection('equipment').get(item.id);
  assert.equal(updatedItem.status, 'available');
});

test('FR-019: reporting a fault on a nonexistent item returns 404', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app.store, { email: 'lm@example.com', role: 'lab_manager' });

  const res = await app.inject('POST', '/api/tickets', { itemId: 'does-not-exist', description: 'Broken' }, { cookie });

  assert.equal(res.status, 404);

  const ticketsInStore = app.store.collection('tickets').all();
  assert.equal(ticketsInStore.length, 0);
});

test('FR-019: renderReportFaultSection shows a placeholder when no item is selected', () => {
  const html = renderReportFaultSection(null, {});
  assert.match(html, /class="card"/);
  assert.ok(html.includes('Select an item in the catalog to report a fault.'));
});

test('FR-019: renderReportFaultSection shows the report-fault button when not reporting', () => {
  const html = renderReportFaultSection({ id: 'eq-1' }, { reporting: false });
  assert.match(html, /class="card"/);
  assert.ok(html.includes('<button class="btn ghost" data-action="report-fault">Report fault</button>'));
  assert.ok(!html.includes('id="report-fault-form"'));
});

test('FR-019: renderReportFaultSection shows the fault report form with description, submit and cancel when reporting', () => {
  const html = renderReportFaultSection({ id: 'eq-1' }, { reporting: true });
  assert.ok(html.includes('id="report-fault-form"'));
  assert.match(html, /<textarea name="description"/);
  assert.match(html, /<button type="submit" class="btn primary"[^>]*>[^<]*Submit/);
  assert.ok(html.includes('<button type="button" class="btn ghost" data-action="cancel-report-fault">Cancel</button>'));
});

test('FR-019: renderReportFaultSection disables the submit button while submitting', () => {
  const html = renderReportFaultSection({ id: 'eq-1' }, { reporting: true, submitting: true });
  const match = html.match(/<button type="submit" class="btn primary"[^>]*>/);
  assert.ok(match, 'expected to find a submit button');
  assert.ok(match[0].includes('disabled'));
});
