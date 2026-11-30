// FR-016: a technician records a sterilizer load's cycle results.
import { html, formData } from '../lib/ui.js';

export function resultBadgeClass(result) {
  if (result === 'pass') return 'green';
  if (result === 'fail') return 'red';
  if (result === 'pending') return 'amber';
  return '';
}

export function renderSummary(load) {
  if (!load) return html`<p class="empty">Select a load above to record its results.</p>`;
  return html`
    <dl class="kv">
      <dt>Load number</dt><dd>${load.number}</dd>
      <dt>Status</dt><dd><span class="badge">${load.status}</span></dd>
      <dt>Physical</dt><dd><span class="badge ${resultBadgeClass(load.physicalResult)}">${load.physicalResult || 'not recorded'}</span></dd>
      <dt>Chemical</dt><dd><span class="badge ${resultBadgeClass(load.chemicalResult)}">${load.chemicalResult || 'not recorded'}</span></dd>
      ${load.biRequired ? html`<dt>Biological</dt><dd><span class="badge ${resultBadgeClass(load.biResult)}">${load.biResult || 'not recorded'}</span></dd>` : ''}
    </dl>`;
}

export default {
  id: 'load-results',
  screen: 'loads',
  title: 'Record cycle results',
  order: 30,
  async mount(element, ctx) {
    let currentLoadId = null;
    let currentLoad = null;

    const render = () => {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <h2>Record cycle results</h2>
            <p class="muted">Select a load above, then record its physical, chemical and (if required) biological indicator results.</p>
          </div>
          <div id="load-results-summary">${renderSummary(currentLoad)}</div>
          <form class="stack" id="load-results-form">
            <div class="row">
              <label class="field">Physical
                <select name="physicalResult" ${currentLoad ? '' : 'disabled'}>
                  <option value=""></option>
                  <option value="pass">pass</option>
                  <option value="fail">fail</option>
                </select>
              </label>
              <label class="field">Chemical
                <select name="chemicalResult" ${currentLoad ? '' : 'disabled'}>
                  <option value=""></option>
                  <option value="pass">pass</option>
                  <option value="fail">fail</option>
                </select>
              </label>
              <label class="field" id="load-results-bi-field" ${currentLoad && currentLoad.biRequired ? '' : 'hidden'}>Biological
                <select name="biResult" ${currentLoad ? '' : 'disabled'}>
                  <option value=""></option>
                  <option value="pass">pass</option>
                  <option value="fail">fail</option>
                  <option value="pending">pending</option>
                </select>
              </label>
            </div>
            <div class="field-error" id="load-results-error"></div>
            <div class="row">
              <button type="submit" class="btn primary" ${currentLoad && currentLoad.status === 'open' ? '' : 'disabled'}>Record results</button>
            </div>
          </form>
        </div>
      `;
      wire();
    };

    const wire = () => {
      const form = element.querySelector('#load-results-form');
      const errorEl = element.querySelector('#load-results-error');
      form.addEventListener('submit', async event => {
        event.preventDefault();
        errorEl.textContent = '';
        try {
          const data = formData(form);
          const body = { physicalResult: data.physicalResult, chemicalResult: data.chemicalResult };
          if (currentLoad && currentLoad.biRequired) body.biResult = data.biResult;
          const result = await ctx.api.post('/api/loads/' + currentLoadId + '/results', body);
          ctx.toast('Results recorded', 'success');
          ctx.events.emit('loads:changed');
          currentLoad = result.load;
          render();
        } catch (err) {
          errorEl.textContent = err.message;
        }
      });
    };

    ctx.events.on('load:selected', async loadId => {
      currentLoadId = loadId;
      const { loads } = await ctx.api.get('/api/loads');
      currentLoad = loads.find(l => l.id === loadId) || null;
      render();
    });

    render();
  },
};
