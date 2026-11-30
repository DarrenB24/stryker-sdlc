// Sign-in/out sessions, lockout and the server's one bootstrap lab manager account.
import { HttpError, requireFields } from '../lib/router.js';
import { hashPassword, verifyPassword, startSession, endSession, sessionUser, audit } from '../lib/accounts.js';

const LOCK_THRESHOLD = 5;
const LOCK_MINUTES = 15;
const SESSION_MINUTES = 24 * 60;

// FR-001: requireUser(req, store) returns the signed-in User or refuses with 401.
export function requireUser(req, store) {
  const user = sessionUser(store, req);
  if (!user) throw new HttpError(401, 'Sign in required');
  return user;
}

// FR-001: requireRole refuses callers whose role isn't allowed and records the refusal.
export function requireRole(req, store, roles) {
  const user = requireUser(req, store);
  if (!roles.includes(user.role)) {
    audit(store, { actorId: user.id, entityType: 'user', entityId: user.id, action: 'access-denied', before: {}, after: { path: req.path, method: req.method } });
    throw new HttpError(403, 'Not allowed for your role');
  }
  return user;
}

function bootstrap(store) {
  const email = process.env.LABLOAN_BOOTSTRAP_EMAIL;
  const password = process.env.LABLOAN_BOOTSTRAP_PASSWORD;
  // FR-002: missing bootstrap config must not stop the server from starting.
  if (!email || !password) {
    console.warn('LABLOAN_BOOTSTRAP_EMAIL and LABLOAN_BOOTSTRAP_PASSWORD are not set; no lab manager account was bootstrapped. Set both environment variables and restart to create the first lab manager account.');
    return;
  }
  // FR-002: restarting with the same configuration must not create a duplicate account.
  if (store.collection('users').all({ email })[0]) return;
  store.collection('users').insert({
    email,
    passwordHash: hashPassword(password),
    role: 'lab_manager',
    active: true,
    failedSignInCount: 0,
    lockedUntil: null,
  });
}

export default function register(router, store) {
  bootstrap(store);

  router.post('/api/session', (req, res) => {
    requireFields(req.body, ['email', 'password']);
    const { email, password } = req.body;
    const users = store.collection('users');
    const user = users.all({ email })[0];
    if (!user) throw new HttpError(401, 'Invalid email or password');
    // FR-001: a deactivated account is always refused.
    if (user.active === false) throw new HttpError(403, 'Account is deactivated');
    // FR-001: a correct password during lockout is still refused.
    if (user.lockedUntil && Date.now() < new Date(user.lockedUntil).getTime()) {
      throw new HttpError(403, 'Account is locked, try again later');
    }
    if (!verifyPassword(password, user.passwordHash)) {
      const failedSignInCount = (user.failedSignInCount || 0) + 1;
      const patch = { failedSignInCount };
      // FR-001: the 5th failure locks the account for 15 minutes; it unlocks automatically once that time passes.
      if (failedSignInCount >= LOCK_THRESHOLD) patch.lockedUntil = new Date(Date.now() + LOCK_MINUTES * 60000).toISOString();
      users.update(user.id, patch);
      throw new HttpError(401, 'Invalid email or password');
    }
    users.update(user.id, { failedSignInCount: 0, lockedUntil: null });
    const { cookie } = startSession(store, user.id, { minutes: SESSION_MINUTES });
    res.header('Set-Cookie', cookie);
    return { user: { id: user.id, email: user.email, role: user.role } };
  });

  router.delete('/api/session', (req) => {
    endSession(store, req);
    return {};
  });
}
