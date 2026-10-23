// Session-based authentication endpoints (TR-025, TR-037, TR-038, TR-039).
import { HttpError } from '../lib/router.js';
import { createSession, requireSession, requireStaff, deleteSession } from '../lib/auth.js';

// TR-030: registration/sign-in also writes a session record, so it is rejected the same way as
// other mutations when the persistence layer failed to load on startup.
function assertPersistenceAvailable(store) {
  if (store.getLoadError()) {
    throw new HttpError(503, 'SERVICE_UNAVAILABLE', 'Persistence layer unavailable');
  }
}

export default function register(router, store) {
  // TR-025: email is required; password is accepted but not validated in v1.
  router.post('/api/auth/login', (req, res) => {
    const email = req.body?.email;
    if (email === undefined || email === null || String(email).trim() === '') {
      throw new HttpError(400, 'MISSING_EMAIL', 'Email is required');
    }
    if (!String(email).includes('@')) {
      throw new HttpError(400, 'INVALID_EMAIL', 'Email must be a valid email address');
    }
    assertPersistenceAvailable(store);
    const session = createSession(store, email);
    res.header('Set-Cookie', `sessionId=${session.id}; Path=/api`);
    res.json({ id: session.id, email: session.email, role: session.role, sessionId: session.id });
  });

  router.post('/api/auth/logout', (req, res) => {
    requireSession(store, req.sessionId);
    deleteSession(store, req.sessionId);
  });

  router.get('/api/me', (req, res) => {
    const session = requireSession(store, req.sessionId);
    res.json({ email: session.email, role: session.role });
  });

  router.get('/api/staff/test', (req, res) => {
    requireStaff(store, req.sessionId);
    res.json({ ok: true });
  });
}
