// Equipment catalog: lab managers add new equipment and edit existing items.
import { html, formData, raw, escapeHtml } from '../lib/ui.js';

const FIELD_LABELS = { assetTag: 'Asset tag', name: 'Name', category: 'Category', location: 'Location',
  calibrationIntervalDays: 'Calibration interval', lastCalibrationDate: 'Last calibration date' };

// FR-007: same assetTag rule as the route's validator.
export function validateAssetTag(assetTag) {
  return /^[A-Za-z0-9-]{3,20}$/.test(String(assetTag)) ? null : 'Invalid assetTag: must be 3-20 letters, digits or hyphens';
}

// FR-007: every field is required; assetTag also has a format rule.
export function validateEquipmentFields(values = {}) {
  const errors = {};
  for (const field of Object.keys(FIELD_LABELS)) {
    const value = values[field];
    if (value === undefined || value === null || String(value).trim() === '') {
      errors[field] = `${FIELD_LABELS[field]} is required`;
      continue;
    }
    if (field === 'assetTag') {
      const tagError = validateAssetTag(value);
      if (tagError) errors.assetTag = tagError;
    }
  }
  return errors;
}

// Builds the bare `<input name="...">` tag the contract pins literally: no type attribute for
// plain text fields, and no value attribute when there is nothing to pre-fill.
function inputTag(name, type, value) {
  const typeAttr = type ? ` type="${type}"` : '';
  const valueAttr = value === undefined || value === null || value === '' ? '' : ` value="${escapeHtml(value)}"`;
  return `<input name="${name}"${typeAttr}${valueAttr}>`;
}

function field(name, label, values, errors, type) {
  return html`<label class="field">${label}
    ${raw(inputTag(name, type, values[name]))}
    ${errors[name] ? html`<span class="field-error">${errors[name]}</span>` : ''}
  </label>`;
}

export function renderAddForm(values = {}, errors = {}) {
  return html`<form id="equipment-add-form">
    <div class="stack">
      <div class="row">
        ${field('assetTag', 'Asset tag', values, errors)}
        ${field('name', 'Name', values, errors)}
      </div>
      <div class="row">
        ${field('category', 'Category', values, errors)}
        ${field('location', 'Location', values, errors)}
      </div>
      <div class="row">
        ${field('calibrationIntervalDays', 'Calibration interval (days)', values, errors, 'number')}
        ${field('lastCalibrationDate', 'Last calibration date', values, errors, 'date')}
      </div>
      <div class="row">
        <button type="submit" class="btn primary">Add equipment</button>
      </div>
    </div>
  </form>`;
}

export function renderEditForm(item = {}, values = {}, errors = {}) {
  const merged = { ...item, ...values };
  return html`<form id="equipment-edit-form">
    <div class="stack">
      <div class="row">
        ${field('assetTag', 'Asset tag', merged, errors)}
        ${field('name', 'Name', merged, errors)}
      </div>
      <div class="row">
        ${field('category', 'Category', merged, errors)}
        ${field('location', 'Location', merged, errors)}
      </div>
      <div class="row">
        ${field('calibrationIntervalDays', 'Calibration interval (days)', merged, errors, 'number')}
        ${field('lastCalibrationDate', 'Last calibration date', merged, errors, 'date')}
      </div>
      <div class="row">
        <button type="submit" class="btn primary">Save changes</button>
      </div>
    </div>
  </form>`;
}

export function addSuccessMessage(calibrationDueDate) {
  return `Equipment added — status Available, due ${calibrationDueDate}`;
}

export function editSuccessMessage() {
  return 'Changes saved — the due date is recalculated if the interval or last calibration date changed';
}

export default {
  id: 'equipment-manage',
  screen: 'catalog',
  title: 'Add & edit equipment',
  order: 20,
  async mount(element, ctx) {
    let addValues = {};
    let addErrors = {};
    let editingItem = null;
    let editValues = {};
    let editErrors = {};

    function render() {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <h2>Add equipment</h2>
            <p>Register a new item in the catalog.</p>
          </div>
          ${renderAddForm(addValues, addErrors)}
        </div>
        ${editingItem ? html`<div class="card">
          <div class="section-head">
            <h2>Edit item</h2>
            <p>Update ${editingItem.assetTag}'s details.</p>
          </div>
          ${renderEditForm(editingItem, editValues, editErrors)}
        </div>` : ''}
      `;
      wire();
    }

    function wire() {
      const addForm = element.querySelector('#equipment-add-form');
      addForm?.addEventListener('submit', async (event) => {
        event.preventDefault();
        const values = formData(addForm);
        addValues = values;
        const errors = validateEquipmentFields(values);
        if (Object.keys(errors).length) {
          addErrors = errors;
          render();
          return;
        }
        addErrors = {};
        try {
          const created = await ctx.api.post('/api/equipment', values);
          ctx.toast(addSuccessMessage(created.calibrationDueDate), 'success');
          addValues = {};
          addErrors = {};
          render();
          ctx.events.emit('equipment:changed', { id: created.id });
        } catch (err) {
          ctx.toast(err.message, 'error');
        }
      });

      const editForm = element.querySelector('#equipment-edit-form');
      editForm?.addEventListener('submit', async (event) => {
        event.preventDefault();
        const values = formData(editForm);
        editValues = values;
        const errors = validateEquipmentFields(values);
        if (Object.keys(errors).length) {
          editErrors = errors;
          render();
          return;
        }
        editErrors = {};
        try {
          await ctx.api.patch('/api/equipment/' + editingItem.id, values);
          ctx.toast(editSuccessMessage(), 'success');
          ctx.events.emit('equipment:changed', { id: editingItem.id });
        } catch (err) {
          ctx.toast(err.message, 'error');
        }
      });
    }

    render();

    const unsubscribe = ctx.events.on('equipment:edit', item => {
      editingItem = item;
      editValues = {};
      editErrors = {};
      render();
    });

    return () => unsubscribe();
  },
};
