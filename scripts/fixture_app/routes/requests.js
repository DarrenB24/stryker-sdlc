import { HttpError, requireFields } from '../lib/router.js';

export const PRIORITIES = ['low', 'medium', 'high'];
export const STATUSES = ['submitted', 'assigned', 'approved', 'rejected'];

export function validateRequest(body) {
  requireFields(body, ['title', 'requester']);
  const priority = body.priority || 'medium';
  if (!PRIORITIES.includes(priority)) throw new HttpError(400, `priority must be one of: ${PRIORITIES.join(', ')}`);
  const title = String(body.title).trim();
  if (title.length > 120) throw new HttpError(400, 'title must be 120 characters or fewer');
  return { title, description: String(body.description || '').trim(), priority, requester: String(body.requester).trim() };
}

export default function register(router, store) {
  const requests = store.collection('requests');

  router.get('/api/requests', req => {
    const { status, q, requester } = req.query;
    if (status && !STATUSES.includes(status)) throw new HttpError(400, `status must be one of: ${STATUSES.join(', ')}`);
    let rows = requests.all();
    if (status) rows = rows.filter(r => r.status === status);
    if (requester) rows = rows.filter(r => r.requester.toLowerCase() === requester.toLowerCase());
    if (q) rows = rows.filter(r => `${r.title} ${r.description}`.toLowerCase().includes(q.toLowerCase()));
    return rows.sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  });

  router.get('/api/requests/:id', req => {
    const request = requests.get(req.params.id);
    if (!request) throw new HttpError(404, 'Request not found');
    return request;
  });

  router.post('/api/requests', (req, res) => {
    const data = validateRequest(req.body);
    const created = requests.insert({ ...data, status: 'submitted', assignee: null, decisionReason: '',
      history: [{ at: new Date().toISOString(), event: `Submitted by ${data.requester}` }] });
    res.status(201).json(created);
  });
}
