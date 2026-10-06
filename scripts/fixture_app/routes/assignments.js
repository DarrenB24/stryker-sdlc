import { HttpError, requireFields } from '../lib/router.js';

const OPEN = ['submitted', 'assigned'];

export default function register(router, store) {
  const approvers = store.collection('approvers');
  const requests = store.collection('requests');

  router.get('/api/approvers', () => approvers.all().sort((a, b) => a.name.localeCompare(b.name)));

  router.post('/api/approvers', (req, res) => {
    requireFields(req.body, ['name']);
    const name = String(req.body.name).trim();
    if (approvers.all().some(a => a.name.toLowerCase() === name.toLowerCase())) throw new HttpError(409, `${name} is already an approver`);
    res.status(201).json(approvers.insert({ name }));
  });

  // Operations managers assign or reassign an approver until the request is decided.
  router.put('/api/requests/:id/assignee', req => {
    requireFields(req.body, ['approver', 'manager']);
    const request = requests.get(req.params.id);
    if (!request) throw new HttpError(404, 'Request not found');
    if (!OPEN.includes(request.status)) throw new HttpError(409, `A ${request.status} request cannot be reassigned`);
    const approver = approvers.all().find(a => a.name === req.body.approver);
    if (!approver) throw new HttpError(400, `${req.body.approver} is not an approver`);
    const event = `${request.assignee ? 'Reassigned' : 'Assigned'} to ${approver.name} by ${String(req.body.manager).trim()}`;
    return requests.update(request.id, { assignee: approver.name, status: 'assigned', history: [...request.history, { at: new Date().toISOString(), event }] });
  });
}
