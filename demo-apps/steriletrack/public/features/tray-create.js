// FR-008: Supervisor adds a tray to the catalog.
import { html, formData } from '../lib/ui.js';

// FR-008: an instrument's expected count must be a whole number of 0 or more.
export function validateInstrumentCount(expectedCount) {
  return Number.isInteger(expectedCount) && expectedCount >= 0;
}

function instrumentRow() {
  return html`<div class="row instrument-row">
    <input name="instrumentName[]" placeholder="Instrument name">
    <input name="instrumentCount[]" type="number" min="0" step="1" placeholder="Expected count">
    <button type="button" class="btn ghost small" data-remove-instrument>Remove</button>
  </div>`;
}

// Maps the server's {error} message to the field it names, or null for a generic error.
function fieldFor(message) {
  if (message.startsWith('tray id')) return 'code';
  if (message === 'Missing required field: name') return 'name';
  if (message === 'Missing required field: serviceLine') return 'serviceLine';
  if (message === 'Missing required field: code') return 'code';
  if (message === 'Missing required field: method') return 'method';
  if (message === 'Missing required field: wrapping') return 'wrapping';
  if (message.startsWith('method must be')) return 'method';
  if (message.startsWith('wrapping must be')) return 'wrapping';
  return null;
}

export default {
  id: 'tray-create',
  screen: 'trays',
  title: 'New tray',
  order: 10,
  async mount(element, ctx) {
    element.innerHTML = html`<div class="card">
      <div class="section-head">
        <h2>New tray</h2>
        <p class="muted">Add a tray to the catalog.</p>
      </div>
      <form>
        <div class="row">
          <div class="field" data-field="code">
            <label for="tray-code">Tray ID</label>
            <input id="tray-code" name="code" placeholder="TR-00001">
            <p class="small error" data-error-for="code" hidden></p>
          </div>
          <div class="field" data-field="name">
            <label for="tray-name">Name</label>
            <input id="tray-name" name="name" placeholder="Basic Pack">
            <p class="small error" data-error-for="name" hidden></p>
          </div>
          <div class="field" data-field="serviceLine">
            <label for="tray-service-line">Service line</label>
            <input id="tray-service-line" name="serviceLine" placeholder="Ortho">
            <p class="small error" data-error-for="serviceLine" hidden></p>
          </div>
        </div>
        <div class="row">
          <div class="field" data-field="method">
            <label for="tray-method">Method</label>
            <select id="tray-method" name="method">
              <option value="steam">Steam</option>
              <option value="low_temperature">Low temperature</option>
            </select>
            <p class="small error" data-error-for="method" hidden></p>
          </div>
          <div class="field" data-field="wrapping">
            <label for="tray-wrapping">Wrapping</label>
            <select id="tray-wrapping" name="wrapping">
              <option value="wrap">Wrap</option>
              <option value="rigid_container">Rigid container</option>
            </select>
            <p class="small error" data-error-for="wrapping" hidden></p>
          </div>
          <div class="field" data-field="hasImplants">
            <label><input type="checkbox" name="hasImplants"> Contains implants</label>
          </div>
        </div>
        <div class="stack" data-instruments>${instrumentRow()}</div>
        <div class="row">
          <button type="button" class="btn ghost" data-add-instrument>+ Add instrument</button>
        </div>
        <p class="small error" data-form-error hidden></p>
        <div class="row">
          <button type="submit" class="btn primary">Add tray</button>
        </div>
      </form>
    </div>`;

    const form = element.querySelector('form');
    const instrumentsBox = element.querySelector('[data-instruments]');
    const formError = element.querySelector('[data-form-error]');

    element.querySelector('[data-add-instrument]').addEventListener('click', () => {
      instrumentsBox.insertAdjacentHTML('beforeend', instrumentRow());
    });

    instrumentsBox.addEventListener('click', event => {
      if (event.target.closest('[data-remove-instrument]')) {
        event.target.closest('.instrument-row').remove();
      }
    });

    function clearErrors() {
      for (const el of element.querySelectorAll('[data-error-for]')) { el.hidden = true; el.textContent = ''; }
      formError.hidden = true;
      formError.textContent = '';
    }

    function showError(message) {
      const field = fieldFor(message);
      const target = field && element.querySelector(`[data-error-for="${field}"]`);
      if (target) { target.hidden = false; target.textContent = message; }
      else { formError.hidden = false; formError.textContent = message; }
    }

    form.addEventListener('submit', async event => {
      event.preventDefault();
      clearErrors();
      const data = formData(form);
      const names = [...form.querySelectorAll('[name="instrumentName[]"]')].map(el => el.value);
      const counts = [...form.querySelectorAll('[name="instrumentCount[]"]')].map(el => el.value);
      const instruments = names.map((name, i) => ({ name, expectedCount: Number(counts[i]) }));
      try {
        const { tray } = await ctx.api.post('/api/trays', {
          code: data.code,
          name: data.name,
          serviceLine: data.serviceLine,
          method: data.method,
          wrapping: data.wrapping,
          hasImplants: data.hasImplants,
          instruments,
        });
        ctx.toast(`Tray ${tray.code} added`, 'success');
        ctx.events.emit('trays:changed');
        form.reset();
        instrumentsBox.innerHTML = instrumentRow();
      } catch (err) {
        showError(err.message);
      }
    });
  },
};
