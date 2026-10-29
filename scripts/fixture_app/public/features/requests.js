import { html, formData, formatDate } from '../lib/ui.js';

const TONE = { submitted: '', assigned: 'amber', approved: 'green', rejected: 'red' };

export function statusBadge(status) {
  return html`<span class="badge ${TONE[status] || ''}">${status}</span>`;
}

export function renderRequestList(rows) {
  if (!rows.length) return html`<div class="card empty"><p class="muted">No requests match these filters yet.</p></div>`;
  return html`${rows.map(r => html`<article class="card">
    <div class="row spread"><h3>${r.title}</h3>${statusBadge(r.status)}</div>
    <p class="muted">${r.priority} priority · by ${r.requester} · ${formatDate(r.createdAt)}${r.assignee ? ` · approver ${r.assignee}` : ''}</p>
    ${r.description ? html`<p>${r.description}</p>` : ''}
    ${r.decisionReason ? html`<p><strong>Decision reason:</strong> ${r.decisionReason}</p>` : ''}
    <details><summary class="muted">History (${r.history.length})</summary><ul>${r.history.map(h => html`<li>${formatDate(h.at)}: ${h.event}</li>`)}</ul></details>
  </article>`)}`;
}

export default {
  id: 'requests',
  screen: 'requests',
  title: 'Requests',
  order: 10,
  async mount(el, ctx) {
    el.innerHTML = html`
      <div class="card">
        <h2>Submit a request</h2>
        <form id="request-form" class="stack">
          <div class="row">
            <label class="field">Title<input name="title" maxlength="120" required placeholder="What do you need?"></label>
            <label class="field">Priority<select name="priority"><option>low</option><option selected>medium</option><option>high</option></select></label>
            <label class="field">Your name<input name="requester" required placeholder="Requester"></label>
          </div>
          <label class="field">Details<textarea name="description" placeholder="Context the approver needs"></textarea></label>
          <div class="row"><button type="submit">Submit request</button></div>
        </form>
      </div>
      <div class="row spread"><h2>All requests</h2>
        <div class="row">
          <input id="request-search" type="search" placeholder="Search titles" aria-label="Search requests">
          <select id="request-status" aria-label="Filter by status"><option value="">All statuses</option><option>submitted</option><option>assigned</option><option>approved</option><option>rejected</option></select>
        </div>
      </div>
      <div id="request-list"><p class="muted">Loading…</p></div>`;
    const list = el.querySelector('#request-list');
    const search = el.querySelector('#request-search');
    const status = el.querySelector('#request-status');
    const load = async () => {
      const params = new URLSearchParams();
      if (status.value) params.set('status', status.value);
      if (search.value.trim()) params.set('q', search.value.trim());
      try {
        list.innerHTML = renderRequestList(await ctx.api.get('/api/requests?' + params));
      } catch (err) {
        list.innerHTML = html`<div class="card error">${err.message}</div>`;
      }
    };
    el.querySelector('#request-form').addEventListener('submit', async event => {
      event.preventDefault();
      const form = event.currentTarget;
      try {
        const created = await ctx.api.post('/api/requests', formData(form));
        form.reset();
        ctx.toast(`Submitted "${created.title}"`, 'success');
        ctx.events.emit('requests:changed');
      } catch (err) {
        ctx.toast(err.message, 'error');
      }
    });
    search.addEventListener('input', load);
    status.addEventListener('change', load);
    const off = ctx.events.on('requests:changed', load);
    await load();
    return off;
  },
};
