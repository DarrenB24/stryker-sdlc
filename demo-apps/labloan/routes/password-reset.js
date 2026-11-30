import { HttpError, requireFields } from '../lib/router.js';
import { hashPassword, audit } from '../lib/accounts.js';
import { requireRole } from '../routes/auth.js';

export default function register(router, store) {
  // FR-004, FR-005: lab manager resets a user's password; non-lab_manager callers are refused
  router.post('/api/users/:id/reset-password', (req) => {
    const actor = requireRole(req, store, ['lab_manager']);

    const user = store.collection('users').get(req.params.id);
    if (!user) throw new HttpError(404, 'User not found');

    requireFields(req.body, ['newPassword']);

    // FR-004: refuse a new password under 12 characters, naming the field and the rule
    if (String(req.body.newPassword).length < 12) {
      throw new HttpError(400, 'newPassword must be at least 12 characters');
    }

    store.collection('users').update(user.id, {
      passwordHash: hashPassword(req.body.newPassword),
      failedSignInCount: 0,
    });

    // FR-004: audit the password change without ever recording the plaintext password
    audit(store, {
      actorId: actor.id,
      entityType: 'user',
      entityId: user.id,
      action: 'update',
      before: { passwordHash: '[hidden]' },
      after: { passwordHash: '[hidden]' },
    });

    return {};
  });
}
