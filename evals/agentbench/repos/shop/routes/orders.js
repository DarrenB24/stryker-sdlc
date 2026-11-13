import { HttpError, requireFields } from '../lib/router.js';

// Orders a shop counter takes: an item and a quantity of at least one.
export default function register(router, store) {
  const orders = store.collection('orders');
  router.get('/api/orders', () => orders.all());
  router.post('/api/orders', (req, res) => {
    requireFields(req.body, ['item', 'quantity']);
    const quantity = Number(req.body.quantity);
    if (!Number.isInteger(quantity) || quantity < 1) throw new HttpError(400, 'quantity must be a whole number of at least 1');
    res.status(201);
    return orders.insert({ item: String(req.body.item).trim(), quantity });
  });
}
