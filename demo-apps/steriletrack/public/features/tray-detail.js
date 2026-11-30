// FR-009: Supervisor edits a tray. FR-011: any user views a tray's history.
import { html, formatDate, formData, raw } from '../lib/ui.js';

const METHOD_OPTIONS = [['steam', 'Steam'], ['low_temperature', 'Low temperature']];
const WRAPPING_OPTIONS = [['wrap', 'Wrap'], ['rigid_container', 'Rigid container']];

export function humanize(value) {
  if (value === undefined || value === null) return '';
  const spaced = String(value).replace(/[-_]+/g, ' ');
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function renderDetail(tray, instruments) {
  if (!tray) return html`<div class="card empty">Select a tray above to view its details.</div>`;
  return html`<div class="card">
    <div class="section-head">
      <div>
        <h2>${tray.code}</h2>
        <p class="muted">${tray.name}</p>
      </div>
      <button type="button" class="btn ghost" data-action="edit-tray">Edit tray</button>
    </div>
    <dl class="kv">
      <dt>Service line</dt><dd>${tray.serviceLine}</dd>
      <dt>Method</dt><dd>${humanize(tray.method)}</dd>
      <dt>Wrapping</dt><dd>${humanize(tray.wrapping)}</dd>
      <dt>Implants</dt><dd>${tray.hasImplants ? 'Yes' : 'No'}</dd>
      <dt>Status</dt><dd><span class="badge accent">${humanize(tray.status)}</span></dd>
      <dt>Expiry date</dt><dd>${tray.sterileExpiryDate ? formatDate(tray.sterileExpiryDate) : '—'}</dd>
    </dl>
    <div class="section-head"><h3>Instruments</h3></div>
    <ul class="list">
      ${(instruments || []).map(item => html`<li><span>${item.name}</span><span>${String(item.expectedCount)}</span></li>`)}
    </ul>
  </div>`;
}

export function renderHistory(events) {
  if (!events || events.length === 0) {
    return html`<div class="card empty">No activity yet for this tray.</div>`;
  }
  return html`<div class="card">
    <div class="section-head"><h3>Tray history</h3></div>
    <ol class="timeline">
      ${events.map(event => html`<li>
        <strong>${humanize(event.type)}</strong>
        <span class="muted">${formatDate(event.at)}</span>
        <div>${event.details}</div>
      </li>`)}
    </ol>
  </div>`;
}

function instrumentRow(item = {}) {
  return html`<div class="row instrument-row">
    <input type="hidden" name="instrumentId[]" value="${item.id || ''}">
    <input name="instrumentName[]" placeholder="Instrument name" value="${item.name || ''}">
    <input name="instrumentCount[]" type="number" min="0" step="1" placeholder="Expected count" value="${item.expectedCount ?? ''}">
  </div>`;
}

function renderForm(tray, instruments) {
  return html`<div class="card">
    <div class="section-head"><h3>Edit tray</h3></div>
    <form data-form="edit-tray">
      <div class="row">
        <div class="field">
          <label for="edit-name">Name</label>
          <input id="edit-name" name="name" value="${tray.name}">
        </div>
        <div class="field">
          <label for="edit-service-line">Service line</label>
          <input id="edit-service-line" name="serviceLine" value="${tray.serviceLine}">
        </div>
      </div>
      <div class="row">
        <div class="field">
          <label for="edit-method">Method</label>
          <select id="edit-method" name="method">
            ${METHOD_OPTIONS.map(([value, label]) => html`<option value="${value}" ${value === tray.method ? raw(' selected') : ''}>${label}</option>`)}
          </select>
        </div>
        <div class="field">
          <label for="edit-wrapping">Wrapping</label>
          <select id="edit-wrapping" name="wrapping">
            ${WRAPPING_OPTIONS.map(([value, label]) => html`<option value="${value}" ${value === tray.wrapping ? raw(' selected') : ''}>${label}</option>`)}
          </select>
        </div>
        <div class="field">
          <label><input type="checkbox" name="hasImplants" ${tray.hasImplants ? raw('checked') : ''}> Contains implants</label>
        </div>
      </div>
      <div class="stack" data-instruments>${instruments.map(item => instrumentRow(item))}</div>
      <div class="row">
        <button type="button" class="btn ghost" data-add-instrument>+ Add instrument</button>
      </div>
      <p class="small error" data-form-error hidden></p>
      <div class="row">
        <button type="submit" class="btn primary">Save changes</button>
        <button type="button" class="btn ghost" data-action="cancel-edit">Cancel</button>
      </div>
    </form>
  </div>`;
}

export default {
  id: 'tray-detail',
  screen: 'trays',
  title: 'Tray detail',
  order: 40,
  mount(element, ctx) {
    const state = { trayId: null, tray: null, instruments: [], events: [], editing: false };

    function render() {
      const detailMarkup = state.editing && state.tray
        ? renderForm(state.tray, state.instruments)
        : renderDetail(state.tray, state.instruments);
      element.innerHTML = html`${detailMarkup}${renderHistory(state.events)}`;

      const editBtn = element.querySelector('[data-action="edit-tray"]');
      if (editBtn) editBtn.addEventListener('click', () => { state.editing = true; render(); });

      const cancelBtn = element.querySelector('[data-action="cancel-edit"]');
      if (cancelBtn) cancelBtn.addEventListener('click', () => { state.editing = false; render(); });

      const addInstrumentBtn = element.querySelector('[data-add-instrument]');
      if (addInstrumentBtn) {
        addInstrumentBtn.addEventListener('click', () => {
          element.querySelector('[data-instruments]').insertAdjacentHTML('beforeend', instrumentRow());
        });
      }

      const form = element.querySelector('[data-form="edit-tray"]');
      if (form) {
        form.addEventListener('submit', async event => {
          event.preventDefault();
          const formError = element.querySelector('[data-form-error]');
          formError.hidden = true;
          formError.textContent = '';

          const data = formData(form);
          const ids = [...form.querySelectorAll('[name="instrumentId[]"]')].map(el => el.value);
          const names = [...form.querySelectorAll('[name="instrumentName[]"]')].map(el => el.value);
          const counts = [...form.querySelectorAll('[name="instrumentCount[]"]')].map(el => el.value);
          const instruments = names.map((name, i) => {
            const entry = { name, expectedCount: Number(counts[i]) };
            if (ids[i]) entry.id = ids[i];
            return entry;
          });

          try {
            const response = await ctx.api.put('/api/trays/' + state.trayId, {
              name: data.name,
              serviceLine: data.serviceLine,
              method: data.method,
              wrapping: data.wrapping,
              hasImplants: data.hasImplants,
              instruments,
            });
            state.tray = response.tray;
            state.instruments = response.instruments;
            state.editing = false;
            ctx.toast('Tray updated', 'success');
            ctx.events.emit('tray:changed', { id: state.trayId });
            render();
          } catch (err) {
            formError.hidden = false;
            formError.textContent = err.message;
            ctx.toast(err.message, 'error');
          }
        });
      }
    }

    render();

    async function load(trayId) {
      state.trayId = trayId;
      state.editing = false;
      try {
        const [detail, history] = await Promise.all([
          ctx.api.get('/api/trays/' + trayId),
          ctx.api.get('/api/trays/' + trayId + '/history'),
        ]);
        state.tray = detail.tray;
        state.instruments = detail.instruments;
        state.events = history.events;
        render();
      } catch (err) {
        ctx.toast(err.message, 'error');
      }
    }

    const off = ctx.events.on('tray:selected', load);
    return () => off();
  },
};
