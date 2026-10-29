import { html } from '../lib/ui.js';

export function assignableRows(requests) {
  return requests.filter(r => r.status === 'submitted' || r.status === 'assigned');
}

export default {
  id: 'assignments',
  screen: 'assignments',
  title: 'Assign approvers',
  order: 20,
  async mount(el, ctx) {
    el.innerHTML = html`
      <div class="card">
        <div class="row spread"><h2>Assign approvers</h2><label class="field">Acting manager<input id="manager" placeholder="Your name" value="Operations manager"></label></div>
        <p class="muted">Pick an approver for each open request. You can reassign until the request is decided.</p>
        <div id="assign-table"><p class="muted">Loading…</p></div>
      </div>
      <div class="card">
        <h3>Approvers</h3>
        <form id="approver-form" class="row"><label class="field">Name<input name="name" required placeholder="Add an approver"></label><button type="submit">Add approver</button></form>
        <ul id="approver-list" class="pill-list"></ul>
      </div>`;
    const table = el.querySelector('#assign-table');
    const list = el.querySelector('#approver-list');
    const load = async () => {
      const [requests, approvers] = await Promise.all([ctx.api.get('/api/requests'), ctx.api.get('/api/approvers')]);
      list.innerHTML = approvers.length ? html`${approvers.map(a => html`<li class="badge">${a.name}</li>`)}` : html`<li class="muted">No approvers yet. Add one to start assigning.</li>`;
      const rows = assignableRows(requests);
      table.innerHTML = rows.length ? html`<table class="table"><thead><tr><th>Request</th><th>Priority</th><th>Status</th><th>Approver</th></tr></thead><tbody>
        ${rows.map(r => html`<tr><td><strong>${r.title}</strong><br><span class="muted">by ${r.requester}</span></td><td>${r.priority}</td><td><span class="badge ${r.status === 'assigned' ? 'amber' : ''}">${r.status}</span></td>
          <td><select data-id="${r.id}" aria-label="Approver for ${r.title}" ${approvers.length ? '' : 'disabled'}><option value="">Choose…</option>${approvers.map(a => html`<option ${a.name === r.assignee ? 'selected' : ''}>${a.name}</option>`)}</select></td></tr>`)}
        </tbody></table>` : html`<p class="muted">No open requests need an approver.</p>`;
    };
    table.addEventListener('change', async event => {
      const select = event.target.closest('select[data-id]');
      if (!select || !select.value) return;
      try {
        const updated = await ctx.api.put(`/api/requests/${select.dataset.id}/assignee`, { approver: select.value, manager: el.querySelector('#manager').value });
        ctx.toast(`${updated.title} → ${updated.assignee}`, 'success');
        ctx.events.emit('requests:changed');
      } catch (err) {
        ctx.toast(err.message, 'error');
        load();
      }
    });
    el.querySelector('#approver-form').addEventListener('submit', async event => {
      event.preventDefault();
      const form = event.currentTarget;
      try {
        await ctx.api.post('/api/approvers', { name: form.name.value });
        form.reset();
        load();
      } catch (err) {
        ctx.toast(err.message, 'error');
      }
    });
    const off = ctx.events.on('requests:changed', load);
    await load();
    return off;
  },
};
