// Member authentication: signup, signin, signout, and the current identity.
import { randomBytes, scryptSync, timingSafeEqual } from 'node:crypto';
import { HttpError } from '../lib/router.js';

const STAFF_EMAILS = ['staff@scoops.test'];
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const SESSION_TTL_MS = 24 * 60 * 60 * 1000;

function isStaff(email) {
  return STAFF_EMAILS.includes(String(email).toLowerCase());
}

function hashPassword(password) {
  const salt = randomBytes(16).toString('hex');
  const hash = scryptSync(password, salt, 64).toString('hex');
  return `${salt}:${hash}`;
}

function verifyPassword(password, passwordHash) {
  const [salt, hash] = String(passwordHash).split(':');
  if (!salt || !hash) return false;
  const candidate = scryptSync(password, salt, 64);
  const stored = Buffer.from(hash, 'hex');
  if (candidate.length !== stored.length) return false;
  return timingSafeEqual(candidate, stored);
}

function setSessionCookie(res, token) {
  res.header('Set-Cookie', `sid=${token}; Path=/; HttpOnly; Max-Age=86400`);
}

function clearSessionCookie(res) {
  res.header('Set-Cookie', 'sid=; Path=/; HttpOnly; Max-Age=0');
}

// Reads req.cookies.sid, looks up a non-expired session, and loads the member it belongs to.
function resolveSession(store, req) {
  const sid = req.cookies?.sid;
  if (!sid) return { member: null, session: null };
  const session = store.collection('sessions').all({ token: sid })[0];
  if (!session || new Date(session.expiresAt).getTime() <= Date.now()) return { member: null, session: null };
  const member = store.collection('members').get(session.memberId);
  return { member, session };
}

function createSession(store, memberId) {
  const token = randomBytes(32).toString('hex');
  return store.collection('sessions').insert({
    memberId,
    token,
    expiresAt: new Date(Date.now() + SESSION_TTL_MS).toISOString(),
  });
}

export default function register(router, store) {
  router.post('/api/auth/signup', (req, res) => {
    const { email, password, displayName } = req.body || {};

    if (!email || !EMAIL_RE.test(String(email).trim())) {
      throw new HttpError(400, 'Please enter a valid email address.');
    }
    if (!password || String(password).length < 8) {
      throw new HttpError(400, 'Password must be at least 8 characters.');
    }
    const trimmedName = displayName === undefined || displayName === null ? '' : String(displayName).trim();
    if (trimmedName.length < 2 || trimmedName.length > 30) {
      throw new HttpError(400, 'Display name must be 2-30 characters.');
    }

    const normalizedEmail = String(email).trim().toLowerCase();
    const members = store.collection('members');
    if (members.all().some(m => m.email.toLowerCase() === normalizedEmail)) {
      throw new HttpError(400, 'This email is already in use.');
    }
    if (members.all().some(m => m.displayName.toLowerCase() === trimmedName.toLowerCase())) {
      throw new HttpError(400, 'This display name is already in use.');
    }

    const member = members.insert({
      email: normalizedEmail,
      passwordHash: hashPassword(String(password)),
      displayName: trimmedName,
    });
    const session = createSession(store, member.id);
    setSessionCookie(res, session.token);
    res.status(201);
    return { id: member.id, email: member.email, displayName: member.displayName };
  });

  router.post('/api/auth/signin', (req, res) => {
    const { email, password } = req.body || {};
    const normalizedEmail = email ? String(email).trim().toLowerCase() : '';
    const member = normalizedEmail ? store.collection('members').all({ email: normalizedEmail })[0] : null;

    if (!email || !password || !member || !verifyPassword(String(password), member.passwordHash)) {
      throw new HttpError(401, 'Invalid email or password.');
    }

    const session = createSession(store, member.id);
    setSessionCookie(res, session.token);
    return { id: member.id, email: member.email, displayName: member.displayName };
  });

  router.post('/api/auth/signout', (req, res) => {
    const { session } = resolveSession(store, req);
    if (!session) throw new HttpError(401, 'Not signed in.');
    store.collection('sessions').remove(session.id);
    clearSessionCookie(res);
    res.status(204);
    return null;
  });

  router.get('/api/auth/me', (req) => {
    const { member } = resolveSession(store, req);
    if (!member) return { signedIn: false };
    return { signedIn: true, id: member.id, email: member.email, displayName: member.displayName, isStaff: isStaff(member.email) };
  });
}
