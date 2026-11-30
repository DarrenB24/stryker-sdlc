import { HttpError } from '../lib/router.js';

// NFR-005: records are retained; nothing is hard-deleted. Each delete route is registered so
// callers get an explicit, consistent rejection instead of falling through to a generic 404/405,
// but no handler ever touches the store.
function reject() {
  throw new HttpError(405, 'Records are retained; deletion is not supported.');
}

export default function register(router, store) {
  router.delete('/api/trays/:id', reject);
  router.delete('/api/loads/:id', reject);
  router.delete('/api/loads/:id/results', reject);
  router.delete('/api/cases/:id', reject);
  router.delete('/api/loads/:id/recall', reject);
  router.delete('/api/audit/:id', reject);
}
