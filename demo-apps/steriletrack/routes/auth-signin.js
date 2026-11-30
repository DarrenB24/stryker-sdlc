// Sign-in, sign-out and the bootstrap supervisor account.
import { requireFields } from '../lib/router.js';
import { hashPassword, verifyPassword, startSession, sessionUser, endSession } from '../lib/accounts.js';

const LOCK_MINUTES = 15;
const LOCK_THRESHOLD = 5;

// UR-001: the app is usable from its first start via a bootstrap supervisor read from the environment.
function bootstrapSupervisor(store) {
  const email = process.env.BOOTSTRAP_SUPERVISOR_EMAIL;
  const password = process.env.BOOTSTRAP_SUPERVISOR_PASSWORD;
  if (!email || !password || password.length < 12) {
    console.warn(
      'Bootstrap supervisor account not created: set BOOTSTRAP_SUPERVISOR_EMAIL and ' +
      'BOOTSTRAP_SUPERVISOR_PASSWORD (12+ characters) in the environment to create one at startup.'
    );
    return;
  }
  const users = store.collection('users');
  if (users.all({ email }).length) return;
  users.insert({ email, passwordHash: hashPassword(password), role: 'supervisor', active: true, failedSignInCount: 0, lockedUntil: null });
}

export default async function register(router, store) {
  bootstrapSupervisor(store);

  router.post('/api/auth/sign-in', (req, res) => {
    requireFields(req.body, ['email', 'password']);
    const { email, password } = req.body;
    const users = store.collection('users');
    const user = users.all({ email })[0];

    // FR-002: an account locked by 5 failed attempts refuses sign-in without checking the password.
    if (user && user.lockedUntil && new Date(user.lockedUntil) > new Date()) {
      return res.error(423, 'Account locked, try again in 15 minutes');
    }
    if (!user) return res.error(401, 'Incorrect email or password');
    // FR-002: a deactivated account refuses sign-in even with correct credentials.
    if (!user.active) return res.error(403, 'Account is deactivated');
    if (!verifyPassword(password, user.passwordHash)) {
      const failedSignInCount = (user.failedSignInCount || 0) + 1;
      users.update(user.id, {
        failedSignInCount,
        ...(failedSignInCount >= LOCK_THRESHOLD ? { lockedUntil: new Date(Date.now() + LOCK_MINUTES * 60000).toISOString() } : {}),
      });
      return res.error(401, 'Incorrect email or password');
    }

    // FR-002: a successful sign-in resets the consecutive-failure count and starts a server-side session.
    users.update(user.id, { failedSignInCount: 0, lockedUntil: null });
    const { cookie } = startSession(store, user.id);
    res.header('Set-Cookie', cookie);
    return { user: { id: user.id, email: user.email, role: user.role } };
  });

  router.post('/api/auth/sign-out', (req, res) => {
    const user = sessionUser(store, req);
    if (!user) return res.error(401, 'Not signed in');
    // FR-002: signing out invalidates the session immediately.
    endSession(store, req);
    return {};
  });
}
