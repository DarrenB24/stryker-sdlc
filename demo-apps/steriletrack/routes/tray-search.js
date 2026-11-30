// GET /api/trays — search and filter the tray catalog (FR-010, FR-012, FR-017).
import { sessionUser } from '../lib/accounts.js';

function effectiveStatus(tray) {
  // FR-017: a stored 'sterile' tray whose expiry has passed always displays as 'expired'.
  if (tray.status === 'sterile' && tray.sterileExpiryDate && new Date(tray.sterileExpiryDate).getTime() <= Date.now()) {
    return 'expired';
  }
  return tray.status;
}

export default function register(router, store) {
  router.get('/api/trays', (req, res) => {
    const user = sessionUser(store, req);
    if (!user) return res.error(401, 'Not signed in');

    const { text, status, serviceLine } = req.query;
    const trays = store.collection('trays').all().map(tray => ({ ...tray, status: effectiveStatus(tray) }));

    const filtered = trays.filter(tray => {
      if (text && text !== '') {
        const needle = text.toLowerCase();
        if (!tray.code.toLowerCase().includes(needle) && !tray.name.toLowerCase().includes(needle)) return false;
      }
      if (status && status !== '' && tray.status !== status) return false;
      if (serviceLine && serviceLine !== '' && tray.serviceLine !== serviceLine) return false;
      return true;
    });

    return {
      trays: filtered.map(({ id, code, name, serviceLine, method, wrapping, status, sterileExpiryDate }) =>
        ({ id, code, name, serviceLine, method, wrapping, status, sterileExpiryDate: sterileExpiryDate ?? null })),
    };
  });
}
