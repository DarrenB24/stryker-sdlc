// FR-015: a technician creates a sterilizer load; everyone signed in can see the loads list.
import { html, formData } from '../lib/ui.js';

export function cycleLabel(value) {
  if (value === 'steam') return 'Steam';
  if (value === 'low_temperature') return 'Low temperature';
  return value;
}

export function statusBadgeClass(status) {
  if (status === 'open') return 'accent';
  if (status === 'released') return 'green';
  if (status === 'failed') return 'red';
  return '';
}

export function renderTable(loads) {
  if (!loads || loads.length === 0) {
    return html`<p class="empty">No open loads yet — create one above from Assembled trays.</p>`;
  }
  const rows = loads.map(load => html`
    <tr class="load-row" data-id="${load.id}">
      <td>${load.number}</td>
      <td>${load.sterilizerId}</td>
      <td>${cycleLabel(load.cycleType)}</td>
      <td><span class="badge ${statusBadgeClass(load.status)}">${load.status}</span></td>
      <td>${load.createdBy}</td>
    </tr>`);
  return html`
    <table class="table">
      <thead>
        <tr><th>Load number</th><th>Sterilizer ID</th><th>Cycle type</th><th>Status</th><th>Created by</th></tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>`;
}

export function renderDetail(load) {
  if (!load) return '';
  return html`
    <dl class="kv">
      <dt>Load number</dt><dd>${load.number}</dd>
      <dt>Sterilizer ID</dt><dd>${load.sterilizerId}</dd>
      <dt>Cycle type</dt><dd>${cycleLabel(load.cycleType)}</dd>
      <dt>Status</dt><dd><span class="badge ${statusBadgeClass(load.status)}">${load.status}</span></dd>
      <dt>Created by</dt><dd>${load.createdBy}</dd>
    </dl>`;
}

export default {
  id: 'load-create',
  screen: 'loads',
  title: 'Sterilizer loads',
  order: 10,
  async mount(element, ctx) {
    let loads = [];
    let selectedId = null;

    const render = () => {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <h2>New load</h2>
            <p class="muted">Start a sterilizer load from Assembled trays.</p>
          </div>
          <form class="stack" id="load-create-form">
            <div class="row">
              <label class="field">Load number
                <input name="number" type="text" placeholder="ST-0042" required>
              </label>
              <label class="field">Sterilizer ID
                <input name="sterilizerId" type="text" required>
              </label>
              <label class="field">Cycle type
                <select name="cycleType" required>
                  <option value="">Select a cycle type</option>
                  <option value="steam">Steam</option>
                  <option value="low_temperature">Low temperature</option>
                </select>
              </label>
            </div>
            <div class="field-error" id="load-create-error"></div>
            <div class="row">
              <button type="submit" class="btn primary">Create load</button>
            </div>
          </form>
        </div>
        <div class="card">
          <div class="section-head">
            <h2>Open and recent loads</h2>
          </div>
          <div id="load-table">${renderTable(loads)}</div>
        </div>
        <div class="card" id="load-detail-card" ${selectedId ? '' : 'hidden'}>
          <div class="section-head">
            <h2>Load detail</h2>
          </div>
          <div id="load-detail">${renderDetail(loads.find(l => l.id === selectedId))}</div>
        </div>
      `;
      wire();
    };

    const wire = () => {
      const form = element.querySelector('#load-create-form');
      const errorEl = element.querySelector('#load-create-error');
      form.addEventListener('submit', async event => {
        event.preventDefault();
        errorEl.textContent = '';
        try {
          const { load } = await ctx.api.post('/api/loads', formData(form));
          form.reset();
          ctx.toast('Load ' + load.number + ' created', 'success');
          ctx.events.emit('loads:changed');
          await refresh();
        } catch (err) {
          errorEl.textContent = err.message;
        }
      });
      for (const row of element.querySelectorAll('.load-row')) {
        row.addEventListener('click', () => {
          selectedId = row.dataset.id;
          ctx.events.emit('load:selected', selectedId);
          const detailCard = element.querySelector('#load-detail-card');
          detailCard.hidden = false;
          element.querySelector('#load-detail').innerHTML = renderDetail(loads.find(l => l.id === selectedId));
        });
      }
    };

    const refresh = async () => {
      const result = await ctx.api.get('/api/loads');
      loads = result.loads;
      render();
    };

    await refresh();
  },
};
