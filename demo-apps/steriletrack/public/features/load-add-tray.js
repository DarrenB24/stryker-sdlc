// FR-015: a technician adds an Assembled tray to the selected load; FR-013 covers Needs repair trays.
import { html, formData } from '../lib/ui.js';

export function methodLabel(value) {
  if (value === 'steam') return 'Steam';
  if (value === 'low_temperature') return 'Low temperature';
  return value;
}

export function renderTrayList(trays) {
  if (!trays || trays.length === 0) {
    return html`<p class="empty">No trays in this load yet.</p>`;
  }
  const rows = trays.map(tray => html`
    <tr>
      <td>${tray.code}</td>
      <td>${tray.name}</td>
      <td>${methodLabel(tray.method)}</td>
    </tr>`);
  return html`
    <table class="table">
      <thead>
        <tr><th>Tray ID</th><th>Name</th><th>Method</th></tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>`;
}

export default {
  id: 'load-add-tray',
  screen: 'loads',
  title: 'Trays in load',
  order: 20,
  async mount(element, ctx) {
    let currentLoadId = null;
    let trays = [];

    const render = () => {
      const disabled = currentLoadId ? '' : 'disabled';
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <h2>Trays in load</h2>
            <p class="muted">Add an Assembled tray to the selected load.</p>
          </div>
          <form class="stack" id="load-add-tray-form">
            <div class="row">
              <label class="field">Tray ID
                <input name="trayId" type="text" placeholder="TR-00001" required ${disabled}>
              </label>
            </div>
            <div class="field-error" id="load-add-tray-error"></div>
            <div class="row">
              <button type="submit" class="btn primary" ${disabled}>Add</button>
            </div>
          </form>
          <div id="load-tray-list">
            ${currentLoadId ? renderTrayList(trays) : html`<p class="empty">select a load above</p>`}
          </div>
        </div>
      `;
      wire();
    };

    const wire = () => {
      const form = element.querySelector('#load-add-tray-form');
      const errorEl = element.querySelector('#load-add-tray-error');
      form.addEventListener('submit', async event => {
        event.preventDefault();
        if (!currentLoadId) return;
        errorEl.textContent = '';
        try {
          const { tray } = await ctx.api.post('/api/loads/' + currentLoadId + '/trays', { trayId: formData(form).trayId });
          form.reset();
          ctx.toast('Tray ' + tray.code + ' added to load', 'success');
          await refreshList();
        } catch (err) {
          errorEl.textContent = err.message;
        }
      });
    };

    const refreshList = async () => {
      if (!currentLoadId) return;
      const result = await ctx.api.get('/api/loads/' + currentLoadId + '/trays');
      trays = result.trays;
      render();
    };

    ctx.events.on('load:selected', async loadId => {
      currentLoadId = loadId;
      await refreshList();
      render();
    });

    render();
  },
};
