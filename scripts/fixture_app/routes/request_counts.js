// The scripted factory's one known change after the build: "show how many requests there are" (fixture_factory.py).
import { STATUSES } from './requests.js';

export function countByStatus(rows) {
  const counts = Object.fromEntries(STATUSES.map(status => [status, 0]));
  for (const row of rows) if (row.status in counts) counts[row.status] += 1;
  return { total: rows.length, ...counts };
}

export default function register(router, store) {
  router.get('/api/requests-count', () => countByStatus(store.collection('requests').all()));
}
