// Member sign-up, sign-in, sign-out and the session/staff mechanism other feature routes replicate:
//   read req.cookies.sid -> store.collection('sessions').get(sid) -> if missing or expired, signed out
//   otherwise store.collection('members').get(session.memberId) is the signed-in member.
import { randomBytes, scryptSync, timingSafeEqual } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { HttpError, requireFields } from '../lib/router.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const SESSION_TTL_MS = 24 * 60 * 60 * 1000;

function hashPassword(password) {
  const salt = randomBytes(16).toString('hex');
  const hash = scryptSync(password, salt, 64).toString('hex');
  return `${salt}:${hash}`;
}

function verifyPassword(password, passwordHash) {
  try {
    const [salt, hash] = String(passwordHash).split(':');
    const actual = scryptSync(password, salt, 64);
    const expected = Buffer.from(hash, 'hex');
    return actual.length === expected.length && timingSafeEqual(actual, expected);
  } catch {
    return false;
  }
}

function loadStaffAllowlist() {
  const file = process.env.STAFF_ALLOWLIST_FILE || join(ROOT, 'data', 'staff-allowlist.json');
  try {
    const list = JSON.parse(readFileSync(file, 'utf8'));
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

function getSession(req, store) {
  const sid = req.cookies?.sid;
  if (!sid) return null;
  const session = store.collection('sessions').get(sid);
  if (!session) return null;
  if (Date.now() > Date.parse(session.expiresAt)) return null;
  const member = store.collection('members').get(session.memberId);
  if (!member) return null;
  return { session, member };
}

function isStaffEmail(email) {
  const allowlist = loadStaffAllowlist();
  return allowlist.some(e => String(e).toLowerCase() === String(email).toLowerCase());
}

function sidCookie(sessionId) {
  return `sid=${sessionId}; HttpOnly; Path=/; Max-Age=86400`;
}

const CLEAR_COOKIE = 'sid=; HttpOnly; Path=/; Max-Age=0';

export default function register(router, store) {
  router.post('/api/auth/signup', (req, res) => {
    requireFields(req.body, ['email', 'password', 'displayName']);
    const { password } = req.body;
    const email = String(req.body.email).trim().toLowerCase();
    const displayName = String(req.body.displayName).trim();

    if (password.length < 8) throw new HttpError(400, 'Password must be at least 8 characters');
    if (displayName.length < 2 || displayName.length > 30) throw new HttpError(400, 'Display name must be between 2 and 30 characters');

    const members = store.collection('members');
    if (members.all().some(m => m.email === email)) throw new HttpError(400, 'Email is already registered');
    if (members.all().some(m => m.displayName === displayName)) throw new HttpError(400, 'Display name is already taken');

    const member = members.insert({ email, passwordHash: hashPassword(password), displayName });
    const session = store.collection('sessions').insert({ memberId: member.id, expiresAt: new Date(Date.now() + SESSION_TTL_MS).toISOString() });
    res.header('Set-Cookie', sidCookie(session.id));
    res.status(201).json({ member: { id: member.id, email: member.email, displayName: member.displayName, createdAt: member.createdAt } });
  });

  router.post('/api/auth/signin', (req, res) => {
    requireFields(req.body, ['email', 'password']);
    const { password } = req.body;
    const email = String(req.body.email).trim().toLowerCase();

    const member = store.collection('members').all().find(m => m.email === email);
    if (!member || !verifyPassword(password, member.passwordHash)) throw new HttpError(401, 'Invalid email or password');

    const session = store.collection('sessions').insert({ memberId: member.id, expiresAt: new Date(Date.now() + SESSION_TTL_MS).toISOString() });
    res.header('Set-Cookie', sidCookie(session.id));
    res.json({ member: { id: member.id, email: member.email, displayName: member.displayName, createdAt: member.createdAt } });
  });

  router.post('/api/auth/signout', (req, res) => {
    const sid = req.cookies?.sid;
    if (sid && store.collection('sessions').get(sid)) store.collection('sessions').remove(sid);
    res.header('Set-Cookie', CLEAR_COOKIE);
    res.json({});
  });

  router.get('/api/auth/me', (req, res) => {
    const found = getSession(req, store);
    if (!found) return res.json({ member: null, isStaff: false });
    const { member } = found;
    res.json({ member: { id: member.id, email: member.email, displayName: member.displayName }, isStaff: isStaffEmail(member.email) });
  });
}
