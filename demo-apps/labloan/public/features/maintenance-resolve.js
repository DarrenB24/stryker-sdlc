// FR-020: catalog detail region showing the selected item's open maintenance ticket, with
// technician-only Start work / Resolve actions. Tracks selection via the 'equipment:selected'
// event (same convention equipment-retire.js relies on).
import { html, formatDate } from '../lib/ui.js';

const STATUS_LABEL = { open: 'Open', in_progress: 'In progress', resolved: 'Resolved' };

// Pure, DOM-free: the open/in-progress ticket with the most recent createdAt, or undefined.
export function pickOpenTicket(tickets = []) {
  return tickets
    .filter(ticket => ticket.status === 'open' || ticket.status === 'in_progress')
    .sort((a, b) => String(b.createdAt || '').localeCompare(String(a.createdAt || '')))[0];
}

// Pure, DOM-free render so this can be tested under node --test. viewState: { role }.
export function renderTicketDetail(ticket, viewState = {}) {
  const { role } = viewState;

  if (!ticket) {
    return html`
      <div class="card">
        <div class="section-head">
          <h2>Maintenance ticket</h2>
          <p class="hint">No open maintenance ticket for this item.</p>
        </div>
      </div>
    `;
  }

  const statusLabel = STATUS_LABEL[ticket.status] || ticket.status;
  const canStartWork = role === 'technician' && ticket.status === 'open';
  const canResolve = role === 'technician' && ticket.status === 'in_progress';

  return html`
    <div class="card">
      <div class="section-head">
        <h2>Maintenance ticket</h2>
        <span class="badge">${statusLabel}</span>
      </div>
      <dl class="kv">
        <dt>Reported by</dt><dd>${ticket.reportedByEmail || 'Unknown'}</dd>
        <dt>Reported</dt><dd>${formatDate(ticket.createdAt)}</dd>
        <dt>Description</dt><dd>${ticket.description || 'No description provided'}</dd>
      </dl>
      ${canStartWork ? html`<div class="row"><button class="btn primary" data-action="start-work">Start work</button></div>` : ''}
      ${canResolve ? html`<div class="row"><button class="btn primary" data-action="resolve">Resolve</button></div>` : ''}
    </div>
  `;
}

export default {
  id: 'maintenance-resolve',
  screen: 'catalog',
  title: 'Maintenance ticket',
  order: 90,
  async mount(element, ctx) {
    let selected = null;
    let ticket = null;
    const role = ctx.role ?? ctx.user?.role;

    const render = () => {
      element.innerHTML = renderTicketDetail(ticket, { role });
      const startBtn = element.querySelector('[data-action="start-work"]');
      const resolveBtn = element.querySelector('[data-action="resolve"]');
      if (startBtn) startBtn.addEventListener('click', () => updateStatus('in_progress', 'Ticket moved to In progress'));
      if (resolveBtn) resolveBtn.addEventListener('click', () => updateStatus('resolved', 'Ticket resolved — the item returns to Available only if its calibration is not overdue'));
    };

    const load = async () => {
      if (!selected) { ticket = null; render(); return; }
      try {
        const tickets = await ctx.api.get('/api/tickets?itemId=' + encodeURIComponent(selected.id));
        ticket = pickOpenTicket(tickets);
      } catch (err) {
        ticket = null;
        ctx.toast(err.message, 'error');
      }
      render();
    };

    const updateStatus = async (newStatus, message) => {
      try {
        // UR-011: use the canonical resource-identified update path.
        const result = await ctx.api.patch(`/api/tickets/${ticket.id}`, { newStatus });
        ticket = result.ticket;
        ctx.toast(message, 'success');
        render();
        ctx.events.emit('equipment:changed', { id: selected.id });
      } catch (err) {
        ctx.toast(err.message, 'error');
        render();
      }
    };

    ctx.events.on('equipment:selected', item => { selected = item; load(); });
    render();
  },
};
