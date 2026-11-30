// Sign-in, sign-out and session status. Depends on TASK-001's routes/signup.js for isEmailStaff and
// loadStaffAllowlist (frozen exports), rather than reimplementing staff-allowlist logic here.
import { HttpError, requireFields } from '../lib/router.js';
import { verifyPassword, startSession, sessionUser, endSession, SESSION_COOKIE } from '../lib/accounts.js';
import { isEmailStaff, loadStaffAllowlist } from './signup.js';

export default function register(router, store) {
  const allowlist = loadStaffAllowlist();

  router.post('/api/sessions', (req, res) => {
    requireFields(req.body, ['email', 'password']);
    const email = String(req.body.email).trim();
    const user = store.collection('users').all().find(u => String(u.email).toLowerCase() === email.toLowerCase());
    // FR-002: identical message whether the email is unknown or the password is wrong
    if (!user || !verifyPassword(req.body.password, user.passwordHash)) {
      throw new HttpError(401, 'Incorrect email or password');
    }
    // FR-004: staff status is a pure function of the current allowlist, re-evaluated and
    // persisted on every sign-in (both granting and revoking as the allowlist changes)
    const isStaff = isEmailStaff(user.email, allowlist);
    store.collection('users').update(user.id, { isStaff });
    // FR-002: session expires 24 hours after creation
    const { cookie } = startSession(store, user.id, { minutes: 24 * 60 });
    res.header('Set-Cookie', cookie);
    return { accountId: user.id, email: user.email, isStaff };
  });

  router.delete('/api/sessions', (req, res) => {
    // FR-003: invalidate the caller's session and clear the cookie
    endSession(store, req);
    res.header('Set-Cookie', `${SESSION_COOKIE}=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0`);
    return {};
  });

  router.get('/api/sessions/current', (req) => {
    const user = sessionUser(store, req);
    return user ? { signedIn: true, email: user.email, isStaff: Boolean(user.isStaff) } : { signedIn: false, email: null, isStaff: false };
  });
}
