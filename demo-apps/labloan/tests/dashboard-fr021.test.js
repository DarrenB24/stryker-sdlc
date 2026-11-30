import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';

function extractSid(cookie) {
  const match = /sid=([^;]+)/.exec(cookie);
  return `sid=${match[1]}`;
}

async function createUserAndSignIn(store, { email, role }) {
  const users = store.collection('users');
  const user = users.insert({
    email,
    passwordHash: await hashPassword('Password123!'),
    role,
  });
  const { cookie } = await startSession(store, user.id);
  return extractSid(cookie);
}

test('FR-021 lists a ticket created via POST /api/tickets in openTickets', async () => {
  const app = await createApp();
  const store = app.store;

  const managerCookie = await createUserAndSignIn(store, {
    email: 'fr021-manager@example.com',
    role: 'lab_manager',
  });
  const researcherCookie = await createUserAndSignIn(store, {
    email: 'fr021-researcher@example.com',
    role: 'researcher',
  });

  const equipment = store.collection('equipment').insert({
    name: 'FR-021 Test Equipment',
    status: 'available',
  });

  const ticketRes = await app.inject(
    'POST',
    '/api/tickets',
    { itemId: equipment.id },
    { cookie: researcherCookie }
  );
  assert.equal(ticketRes.status, 200);
  assert.ok(ticketRes.body.id);

  const dashRes = await app.inject(
    'GET',
    '/api/dashboard?startDate=2000-01-01&endDate=2100-01-01',
    undefined,
    { cookie: managerCookie }
  );
  assert.equal(dashRes.status, 200);
  const ticketIds = dashRes.body.openTickets.map((t) => t.ticketId);
  assert.ok(ticketIds.includes(ticketRes.body.id));
});
