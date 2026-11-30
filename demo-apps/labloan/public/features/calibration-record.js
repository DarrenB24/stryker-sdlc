// Calibration: record a result for the selected item (technician only). Mounts on the 'catalog'
// screen; tracks the currently selected item via the 'equipment:selected' event.
import { html, raw, formData } from '../lib/ui.js';

// Pure, DOM-free render so this can be tested under node --test. item: Equipment record or null/undefined.
// viewState: { role, errors = {} }.
export function renderCalibrationForm(item, viewState = {}) {
  const { role, errors = {} } = viewState;
  // FR-018: the calibration form is visible to technicians only.
  if (role !== 'technician') return '';

  if (!item) {
    return html`
      <div class="card">
        <div class="section-head">
          <h2>Record a calibration for this item</h2>
          <p class="hint">Select an item in the catalog to record a calibration for it.</p>
        </div>
      </div>
    `;
  }

  return html`
    <div class="card">
      <div class="section-head">
        <h2>Record a calibration for this item</h2>
        <p class="hint">Record a Pass or Fail result and its certificate reference.</p>
      </div>
      <form class="stack">
        ${errors.general ? html`<p class="error">${raw(errors.general)}</p>` : ''}
        <div class="row">
          <label class="field">Date
            <input type="date" name="date">
          </label>
          <label class="field">Result
            <select name="result">
              <option value="Pass">Pass</option>
              <option value="Fail">Fail</option>
            </select>
          </label>
        </div>
        ${errors.result ? html`<p class="error">${raw(errors.result)}</p>` : ''}
        <label class="field">Certificate reference
          <input type="text" name="certificateReference">
        </label>
        ${errors.certificateReference ? html`<p class="error">${raw(errors.certificateReference)}</p>` : ''}
        <button type="submit">Record calibration</button>
      </form>
    </div>
  `;
}

export default {
  id: 'calibration-record',
  screen: 'catalog',
  title: 'Record a calibration',
  order: 30,
  async mount(element, ctx) {
    let selected = null;
    let errors = {};

    const role = ctx.role ?? (ctx.user && ctx.user.role);

    const render = () => {
      element.innerHTML = renderCalibrationForm(selected, { role, errors });
      const form = element.querySelector('form');
      if (!form) return;
      form.addEventListener('submit', async e => {
        e.preventDefault();
        const { date, result, certificateReference } = formData(form);
        try {
          const response = await ctx.api.post(`/api/equipment/${selected.id}/calibrations`, { date, result, certificateReference });
          errors = {};
          render();
          ctx.toast('Calibration recorded — a Pass sets the next due date, a Fail sets the item Out of service', 'success');
          ctx.events.emit('equipment:changed', {
            id: response.equipment.id,
            status: response.equipment.status,
            calibrationDueDate: response.equipment.calibrationDueDate,
          });
        } catch (err) {
          errors = {};
          if (/result/i.test(err.message)) errors.result = err.message;
          else if (/certificateReference/i.test(err.message)) errors.certificateReference = err.message;
          else errors.general = err.message;
          render();
          ctx.toast(err.message, 'error');
        }
      });
    };

    ctx.events.on('equipment:selected', item => { selected = item; errors = {}; render(); });
    render();
  },
};
