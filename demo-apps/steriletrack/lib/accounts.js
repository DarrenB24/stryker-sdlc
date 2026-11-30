// Accounts, sessions and the audit trail, shared by every feature so each one reads what the others write. Features
// built in parallel used to write their own: one stored passwords in a format another's sign-in could not read, so no
// created account could sign in (SterileTrack, Nov 12).
//   const user = store.collection('users').insert({ email, role, passwordHash: hashPassword(password) });
//   verifyPassword(password, user.passwordHash)           -> true or false
//   const { cookie } = startSession(store, user.id);       res.header('Set-Cookie', cookie)
//   sessionUser(store, req)                               -> the signed-in user record, or undefined
//   endSession(store, req)                                -> signs the request's session out
//   audit(store, { actorId, entityType: 'tray', entityId: tray.id, action: 'update', before, after })
import { randomBytes, scryptSync, timingSafeEqual } from 'node:crypto';

export const SESSION_COOKIE = 'sid';

export function hashPassword(password) {
  const salt = randomBytes(16).toString('hex');
  return `scrypt:${salt}:${scryptSync(String(password), salt, 64).toString('hex')}`;
}

export function verifyPassword(password, stored) {
  const [scheme, salt, hash] = String(stored || '').split(':');
  if (scheme !== 'scrypt' || !salt || !hash) return false;
  const expected = Buffer.from(hash, 'hex');
  const actual = scryptSync(String(password), salt, expected.length);
  return actual.length === expected.length && timingSafeEqual(actual, expected);
}

export function startSession(store, userId, { minutes = 8 * 60 } = {}) {
  const token = randomBytes(24).toString('hex');
  const expiresAt = new Date(Date.now() + minutes * 60000).toISOString();
  store.collection('sessions').insert({ token, userId, expiresAt });
  return { token, cookie: `${SESSION_COOKIE}=${token}; HttpOnly; Path=/; SameSite=Lax` };
}

function sessionOf(store, req) {
  const token = req?.cookies?.[SESSION_COOKIE];
  if (!token) return undefined;
  const session = store.collection('sessions').all({ token })[0];
  return session && new Date(session.expiresAt) > new Date() ? session : undefined;
}

export function sessionUser(store, req) {
  const session = sessionOf(store, req);
  return session ? store.collection('users').get(session.userId) : undefined;
}

export function endSession(store, req) {
  const session = sessionOf(store, req);
  if (session) store.collection('sessions').remove(session.id);
  return Boolean(session);
}

// One entry per change: who, when, which record (by its store id) and each changed field's old and new value.
export function audit(store, { actorId = null, entityType, entityId, action, before = {}, after = {} }) {
  const changes = {};
  for (const key of new Set([...Object.keys(before || {}), ...Object.keys(after || {})])) {
    if (['updatedAt', 'createdAt', 'passwordHash'].includes(key)) continue;
    if (JSON.stringify(before?.[key]) !== JSON.stringify(after?.[key])) changes[key] = { from: before?.[key] ?? null, to: after?.[key] ?? null };
  }
  return store.collection('audit').insert({ actorId, entityType, entityId, action, changes, at: new Date().toISOString() });
}
