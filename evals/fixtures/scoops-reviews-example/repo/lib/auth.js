// Server-side session authentication (DEC-011, DEC-012). Sessions live in the store's
// sessions collection; staff role is resolved from a local JSON allowlist (staff.config.json).
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { HttpError } from './router.js';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const STAFF_CONFIG = join(ROOT, 'staff.config.json');
const SESSION_TTL_MS = 24 * 60 * 60 * 1000;

export function getStaffAllowlist() {
  try {
    const parsed = JSON.parse(readFileSync(STAFF_CONFIG, 'utf8'));
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function isStaffEmail(email) {
  const needle = String(email).trim().toLowerCase();
  return getStaffAllowlist().some(entry => String(entry).trim().toLowerCase() === needle);
}

export function getSession(store, sessionId) {
  if (!sessionId) return undefined;
  return store.collection('sessions').get(sessionId);
}

export function isSessionValid(session) {
  if (!session) return false;
  return new Date(session.expiresAt).getTime() > Date.now();
}

export function createSession(store, email) {
  const role = isStaffEmail(email) ? 'staff' : 'member';
  const expiresAt = new Date(Date.now() + SESSION_TTL_MS).toISOString();
  return store.collection('sessions').insert({ email, role, expiresAt });
}

export function requireSession(store, sessionId) {
  const session = getSession(store, sessionId);
  if (!isSessionValid(session)) throw new HttpError(401, 'UNAUTHORIZED', 'Valid session required');
  return session;
}

export function requireStaff(store, sessionId) {
  const session = requireSession(store, sessionId);
  if (session.role !== 'staff') throw new HttpError(403, 'FORBIDDEN', 'Staff role required');
  return session;
}

export function deleteSession(store, sessionId) {
  if (!sessionId) return false;
  return store.collection('sessions').remove(sessionId);
}
