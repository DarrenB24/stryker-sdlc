import { html, formatDate } from '../lib/ui.js';

export function renderQueue(rows) {
  if (!rows.length) return html`<div class="card empty"><p class="muted">Nothing is waiting for your decision.</p></div>`;
  return html`${rows.map(r => html`<article class="card" data-id="${r.id}">
    <div class="row spread"><h3>${r.title}</h3><span class="badge amber">${r.priority} priority</span></div>
    <p class="muted">by ${r.requester} · ${formatDate(r.createdAt)}</p>
    ${r.description ? html`<p>${r.description}</p>` : ''}
    <label class="field">Reason (required to reject)<input name="reason" placeholder="Why?"></label>
    <div class="row" style="margin-top:10px"><button class="primary" data-decision="approved">Approve</button><button class="danger" data-decision="rejected">Reject</button></div>
  </article>`)}`;
}

export default {
  id: 'approvals',
  screen: 'approvals',
  title: 'My approvals',
  order: 30,
  async mount(el, ctx) {
    el.innerHTML = html`
      <div class="card row spread"><div><h2>My approvals</h2><p class="muted">Requests assigned to you that need a decision.</p></div>
        <label class="field">Approver<input id="approver" placeholder="Your approver name"></label></div>
      <div id="queue"><p class="muted">Enter your approver name to see your queue.</p></div>`;
    const approver = el.querySelector('#approver');
    const queue = el.querySelector('#queue');
    approver.value = localStorage.getItem('approver') || '';
    const load = async () => {
      const name = approver.value.trim();
      if (!name) { queue.innerHTML = html`<p class="muted">Enter your approver name to see your queue.</p>`; return; }
      localStorage.setItem('approver', name);
      try {
        queue.innerHTML = renderQueue(await ctx.api.get('/api/approvals?approver=' + encodeURIComponent(name)));
      } catch (err) {
        queue.innerHTML = html`<div class="card error">${err.message}</div>`;
      }
    };
    queue.addEventListener('click', async event => {
      const button = event.target.closest('button[data-decision]');
      if (!button) return;
      const card = button.closest('[data-id]');
      try {
        const updated = await ctx.api.post(`/api/requests/${card.dataset.id}/decision`, { approver: approver.value.trim(), decision: button.dataset.decision, reason: card.querySelector('[name=reason]').value });
        ctx.toast(`${updated.title}: ${updated.status}`, 'success');
        ctx.events.emit('requests:changed');
      } catch (err) {
        ctx.toast(err.message, 'error');
      }
    });
    approver.addEventListener('change', load);
    const off = ctx.events.on('requests:changed', load);
    await load();
    return off;
  },
};
