// FR-021/FR-023: a supervisor recalls a load, with a confirmation naming its number.
// FR-022: supervisors and auditors view the resulting recall record.
import { html, formatDate } from '../lib/ui.js';

export function recallConfirmMessage(load) {
  return `Recalling load ${load.number} will quarantine its Sterile trays and cannot be undone`;
}

export function renderRecallSection(load, recallInfo) {
  if (!load) return html`<p class="empty">Select a load above to recall it.</p>`;

  const record = recallInfo
    ? html`
      <div class="card" id="recall-record">
        <div class="section-head">
          <h3>Recall record</h3>
        </div>
        <dl class="kv">
          <dt>Recalled by</dt><dd>${recallInfo.recall.initiatedBy}</dd>
          <dt>Recalled at</dt><dd>${formatDate(recallInfo.recall.initiatedAt)}</dd>
        </dl>
        <div class="section-head">
          <h4>Cases the load's trays were issued to</h4>
        </div>
        ${recallInfo.cases.length
          ? html`<ul class="list">${recallInfo.cases.map(c => html`<li>${c.caseNumber}</li>`)}</ul>`
          : html`<p class="empty">No cases</p>`}
        <div class="section-head">
          <h4>Trays quarantined</h4>
        </div>
        ${recallInfo.quarantinedTrays.length
          ? html`<ul class="list">${recallInfo.quarantinedTrays.map(t => html`<li>${t.code}</li>`)}</ul>`
          : html`<p class="empty">No trays were quarantined</p>`}
      </div>`
    : '';

  return html`
    <div class="row">
      <button type="button" class="btn danger" id="recall-load-btn">Recall load</button>
    </div>
    <div class="field-error" id="recall-error"></div>
    ${record}
  `;
}

export default {
  id: 'load-recall',
  screen: 'loads',
  title: 'Recall load',
  order: 50,
  async mount(element, ctx) {
    let currentLoadId = null;
    let currentLoad = null;
    let currentRecallInfo = null;

    const render = () => {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <h2>Recall load</h2>
            <p class="muted">Recall this load to quarantine its Sterile trays; this cannot be undone.</p>
          </div>
          ${renderRecallSection(currentLoad, currentRecallInfo)}
        </div>
      `;
      wire();
    };

    const wire = () => {
      const btn = element.querySelector('#recall-load-btn');
      if (!btn) return;
      const errorEl = element.querySelector('#recall-error');
      btn.addEventListener('click', async () => {
        if (!window.confirm(recallConfirmMessage(currentLoad))) return;
        errorEl.textContent = '';
        try {
          const response = await ctx.api.post('/api/loads/' + currentLoadId + '/recall');
          ctx.toast('Load recalled — see the recall record below.', 'success');
          ctx.events.emit('loads:changed');
          currentRecallInfo = response;
          render();
        } catch (err) {
          errorEl.textContent = err.message;
        }
      });
    };

    ctx.events.on('load:selected', async loadId => {
      currentLoadId = loadId;
      const [{ loads }, recallInfo] = await Promise.all([
        ctx.api.get('/api/loads'),
        ctx.api.get('/api/loads/' + loadId + '/recall').catch(() => null),
      ]);
      currentLoad = loads.find(l => l.id === loadId) || null;
      currentRecallInfo = recallInfo;
      render();
    });

    render();
  },
};
