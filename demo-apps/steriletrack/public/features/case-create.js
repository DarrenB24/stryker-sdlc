// OR coordinator requests and edits a surgical case.
import { html, formData, formatDate } from '../lib/ui.js';

async function loadTrayOptions(ctx) {
  try {
    const result = await ctx.api.get('/api/trays');
    const trays = Array.isArray(result) ? result : Array.isArray(result?.trays) ? result.trays : [];
    return trays.map(t => html`<option value="${t.id}">${[t.code, t.name].filter(Boolean).join(' - ')}</option>`);
  } catch {
    return [];
  }
}

function renderFieldError(errors, field) {
  return errors?.[field] ? html`<p class="error small">${errors[field]}</p>` : '';
}

export default {
  id: 'case-create',
  screen: 'cases',
  title: 'Case requests',
  order: 10,
  async mount(element, ctx) {
    let cases = [];
    let trayOptions = [];
    let selectedId = null;
    let editing = false;
    let createErrors = {};
    let editErrors = {};
    let lockedMessage = '';

    async function refreshCases() {
      const result = await ctx.api.get('/api/cases');
      cases = Array.isArray(result?.cases) ? result.cases : [];
      render();
    }

    function selectedCase() {
      return cases.find(c => c.id === selectedId);
    }

    function render() {
      const current = selectedCase();
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <div>
              <h2>Request trays for a case</h2>
              <p class="muted">Create a case with the trays needed for surgery.</p>
            </div>
          </div>
          <form id="case-create-form" class="stack">
            <div class="row">
              <label class="field">
                <span>Case number</span>
                <input name="caseNumber" type="text" required />
                ${renderFieldError(createErrors, 'caseNumber')}
              </label>
              <label class="field">
                <span>Date and time</span>
                <input name="dateTime" type="datetime-local" required />
                ${renderFieldError(createErrors, 'dateTime')}
              </label>
              <label class="field">
                <span>Operating room</span>
                <input name="operatingRoom" type="text" required />
                ${renderFieldError(createErrors, 'operatingRoom')}
              </label>
            </div>
            <label class="field">
              <span>Trays needed</span>
              <select multiple name="trayIds">${trayOptions}</select>
            </label>
            <div class="row">
              <button type="submit" class="btn primary">Request trays</button>
            </div>
          </form>
        </div>

        <div class="card">
          <div class="section-head">
            <div>
              <h2>Cases</h2>
              <p class="muted">Click a case to see its detail.</p>
            </div>
          </div>
          ${cases.length === 0
            ? html`<p class="empty">No cases yet — request trays for a case above.</p>`
            : html`<table class="table">
                <thead>
                  <tr><th>Case number</th><th>Date and time</th><th>Operating room</th><th>Requested trays</th><th></th></tr>
                </thead>
                <tbody>
                  ${cases.map(c => html`<tr data-id="${c.id}" class="case-row" style="cursor:pointer">
                    <td>${c.caseNumber}</td>
                    <td>${formatDate(c.dateTime)}</td>
                    <td>${c.operatingRoom}</td>
                    <td class="num">${c.requestedTrayCount}</td>
                    <td>${c.locked ? html`<span class="badge red">Locked</span>` : ''}</td>
                  </tr>`)}
                </tbody>
              </table>`}
        </div>

        ${current ? html`
          <div class="card">
            <div class="section-head">
              <div>
                <h2>Case ${current.caseNumber}</h2>
              </div>
              <div class="row">
                ${!current.locked && !editing ? html`<button type="button" class="btn ghost" id="edit-case-btn">Edit case</button>` : ''}
              </div>
            </div>
            ${lockedMessage ? html`<p class="error">${lockedMessage}</p>` : ''}
            ${!editing ? html`
              <dl class="kv">
                <dt>Case number</dt><dd>${current.caseNumber}</dd>
                <dt>Date/time</dt><dd>${formatDate(current.dateTime)}</dd>
                <dt>Operating room</dt><dd>${current.operatingRoom}</dd>
                <dt>Requested trays</dt><dd>${current.requestedTrayCount}</dd>
              </dl>
            ` : html`
              <form id="case-edit-form" class="stack">
                <div class="row">
                  <label class="field">
                    <span>Case number</span>
                    <input name="caseNumber" type="text" value="${current.caseNumber}" required />
                    ${renderFieldError(editErrors, 'caseNumber')}
                  </label>
                  <label class="field">
                    <span>Date and time</span>
                    <input name="dateTime" type="datetime-local" value="${current.dateTime}" required />
                    ${renderFieldError(editErrors, 'dateTime')}
                  </label>
                  <label class="field">
                    <span>Operating room</span>
                    <input name="operatingRoom" type="text" value="${current.operatingRoom}" required />
                    ${renderFieldError(editErrors, 'operatingRoom')}
                  </label>
                </div>
                <label class="field">
                  <span>Trays needed</span>
                  <select multiple name="trayIds">${trayOptions}</select>
                </label>
                <div class="row">
                  <button type="submit" class="btn primary">Save changes</button>
                </div>
              </form>
            `}
          </div>
        ` : ''}
      `;

      element.querySelector('#case-create-form')?.addEventListener('submit', onCreate);
      element.querySelector('#edit-case-btn')?.addEventListener('click', () => { editing = true; editErrors = {}; lockedMessage = ''; render(); });
      element.querySelector('#case-edit-form')?.addEventListener('submit', onEdit);
      element.querySelectorAll('.case-row').forEach(row => {
        row.addEventListener('click', () => {
          selectedId = row.dataset.id;
          editing = false;
          editErrors = {};
          lockedMessage = '';
          render();
        });
      });
    }

    async function onCreate(event) {
      event.preventDefault();
      const form = event.target;
      const data = formData(form);
      const select = form.querySelector('select[name="trayIds"]');
      const trayIds = select ? [...select.selectedOptions].map(o => o.value) : [];
      createErrors = {};
      try {
        const result = await ctx.api.post('/api/cases', { caseNumber: data.caseNumber, dateTime: data.dateTime, operatingRoom: data.operatingRoom, trayIds });
        ctx.toast('Case ' + result.case.caseNumber + ' created', 'success');
        ctx.events.emit('cases:changed');
        await refreshCases();
      } catch (err) {
        const field = ['caseNumber', 'operatingRoom', 'dateTime'].find(name => err.message.toLowerCase().includes(name.toLowerCase()));
        if (field) createErrors = { [field]: err.message };
        else createErrors = { caseNumber: err.message };
        render();
      }
    }

    async function onEdit(event) {
      event.preventDefault();
      const current = selectedCase();
      if (!current) return;
      const form = event.target;
      const data = formData(form);
      const select = form.querySelector('select[name="trayIds"]');
      const trayIds = select ? [...select.selectedOptions].map(o => o.value) : [];
      editErrors = {};
      lockedMessage = '';
      try {
        await ctx.api.put('/api/cases/' + current.id, { caseNumber: data.caseNumber, dateTime: data.dateTime, operatingRoom: data.operatingRoom, trayIds });
        ctx.toast('Changes saved', 'success');
        ctx.events.emit('cases:changed');
        editing = false;
        await refreshCases();
      } catch (err) {
        if (err.message === 'this case is locked because a tray has already been issued to it') {
          lockedMessage = 'This case is locked because a tray has already been issued to it — editing is refused';
        } else {
          const field = ['caseNumber', 'operatingRoom', 'dateTime'].find(name => err.message.toLowerCase().includes(name.toLowerCase()));
          if (field) editErrors = { [field]: err.message };
        }
        render();
      }
    }

    trayOptions = await loadTrayOptions(ctx);
    const unsubscribe = ctx.events.on('cases:changed', refreshCases);
    await refreshCases();

    return () => unsubscribe();
  },
};
