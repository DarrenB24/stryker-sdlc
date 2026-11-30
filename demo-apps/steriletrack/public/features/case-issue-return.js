// Technician issues a tray to a case and returns it after surgery.
import { html, formData, formatDate } from '../lib/ui.js';

async function loadCaseOptions(ctx) {
  try {
    const result = await ctx.api.get('/api/cases');
    const cases = Array.isArray(result?.cases) ? result.cases : [];
    return { cases, options: cases.map(c => html`<option value="${c.id}">${c.caseNumber}</option>`) };
  } catch {
    return { cases: [], options: [] };
  }
}

function renderFieldError(error) {
  return error ? html`<p class="error small">${error}</p>` : '';
}

export default {
  id: 'case-issue-return',
  screen: 'cases',
  title: 'Issue & return trays',
  order: 20,
  async mount(element, ctx) {
    let cases = [];
    let caseOptions = [];
    let selectedCaseId = '';
    let issuances = [];
    let issueError = '';

    function selectedCase() {
      return cases.find(c => c.id === selectedCaseId);
    }

    async function refreshIssuances() {
      if (!selectedCaseId) {
        issuances = [];
        render();
        return;
      }
      const result = await ctx.api.get('/api/cases/' + selectedCaseId + '/issuances');
      issuances = Array.isArray(result?.issuances) ? result.issuances : [];
      render();
    }

    function render() {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <div>
              <h2>Issue &amp; return trays</h2>
              <p class="muted">Pick a case to issue a sterile tray to it, or return one already in use.</p>
            </div>
          </div>
          <div class="row">
            <label class="field">
              <span>Case</span>
              <select name="caseId">
                <option value="">Select a case</option>
                ${caseOptions}
              </select>
            </label>
          </div>

          ${selectedCaseId ? html`
            <form id="issue-tray-form" class="stack">
              <label class="field">
                <span>Tray ID</span>
                <input name="trayCode" type="text" required />
                ${renderFieldError(issueError)}
              </label>
              <div class="row">
                <button type="submit" class="btn primary">Issue</button>
              </div>
            </form>

            ${issuances.length === 0
              ? html`<p class="empty">No trays issued to this case yet.</p>`
              : html`<table class="table">
                  <thead>
                    <tr><th>Tray</th><th>Issued at</th><th>Returned at</th><th></th></tr>
                  </thead>
                  <tbody>
                    ${issuances.map(row => html`<tr>
                      <td>${row.trayCode ?? row.trayId}</td>
                      <td>${formatDate(row.issuedAt)}</td>
                      <td>${row.returnedAt ? formatDate(row.returnedAt) : '—'}</td>
                      <td>${row.returnedAt === null ? html`<button type="button" class="btn ghost return-btn" data-tray-id="${row.trayId}" data-tray-code="${row.trayCode ?? row.trayId}">Return tray</button>` : ''}</td>
                    </tr>`)}
                  </tbody>
                </table>`}
          ` : ''}
        </div>
      `;

      element.querySelector('select[name="caseId"]')?.addEventListener('change', async event => {
        selectedCaseId = event.target.value;
        issueError = '';
        await refreshIssuances();
      });
      element.querySelector('#issue-tray-form')?.addEventListener('submit', onIssue);
      element.querySelectorAll('.return-btn').forEach(btn => {
        btn.addEventListener('click', () => onReturn(btn.dataset.trayId, btn.dataset.trayCode));
      });
    }

    async function onIssue(event) {
      event.preventDefault();
      const current = selectedCase();
      if (!current) return;
      const data = formData(event.target);
      const code = String(data.trayCode || '').trim();
      issueError = '';

      let match;
      try {
        const result = await ctx.api.get('/api/trays?text=' + encodeURIComponent(code));
        const trays = Array.isArray(result?.trays) ? result.trays : [];
        match = trays.find(t => String(t.code).toLowerCase() === code.toLowerCase());
      } catch (err) {
        issueError = err.message;
        render();
        return;
      }

      if (!match) {
        issueError = 'No tray with that ID';
        render();
        return;
      }

      try {
        await ctx.api.post('/api/cases/' + current.id + '/issue', { trayId: match.id });
        ctx.toast('Tray ' + match.code + ' issued to case ' + current.caseNumber, 'success');
        issueError = '';
        await refreshIssuances();
      } catch (err) {
        issueError = err.message;
        render();
      }
    }

    async function onReturn(trayId, trayCode) {
      try {
        await ctx.api.post('/api/trays/' + trayId + '/return');
        ctx.toast('Tray ' + trayCode + ' returned — it is now in Decontamination.', 'success');
        await refreshIssuances();
      } catch (err) {
        ctx.toast(err.message, 'error');
      }
    }

    const loaded = await loadCaseOptions(ctx);
    cases = loaded.cases;
    caseOptions = loaded.options;
    render();
  },
};
