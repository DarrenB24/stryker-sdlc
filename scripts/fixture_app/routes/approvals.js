import { HttpError, requireFields } from '../lib/router.js';

export const DECISIONS = ['approved', 'rejected'];

export function validateDecision(body) {
  requireFields(body, ['approver', 'decision']);
  if (!DECISIONS.includes(body.decision)) throw new HttpError(400, `decision must be one of: ${DECISIONS.join(', ')}`);
  const reason = String(body.reason || '').trim();
  if (body.decision === 'rejected' && !reason) throw new HttpError(400, 'A reason is required to reject a request');
  return { approver: String(body.approver).trim(), decision: body.decision, reason };
}

export default function register(router, store) {
  const requests = store.collection('requests');

  // The approver's queue: requests assigned to them and still waiting for a decision.
  router.get('/api/approvals', req => {
    if (!req.query.approver) throw new HttpError(400, 'Missing required query parameter: approver');
    return requests.all({ status: 'assigned', assignee: req.query.approver });
  });

  router.post('/api/requests/:id/decision', req => {
    const { approver, decision, reason } = validateDecision(req.body);
    const request = requests.get(req.params.id);
    if (!request) throw new HttpError(404, 'Request not found');
    if (request.status !== 'assigned') throw new HttpError(409, `Only an assigned request can be decided; this one is ${request.status}`);
    if (request.assignee !== approver) throw new HttpError(403, `This request is assigned to ${request.assignee}`);
    const event = `${decision === 'approved' ? 'Approved' : 'Rejected'} by ${approver}${reason ? `: ${reason}` : ''}`;
    return requests.update(request.id, { status: decision, decisionReason: reason, history: [...request.history, { at: new Date().toISOString(), event }] });
  });
}
