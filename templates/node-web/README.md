# __APP_TITLE__

Built by the Code Factory from the approved user stories. Runs on Node.js 22+ with no npm packages.

```sh
npm start          # http://127.0.0.1:3000 (PORT and HOST override)
npm test           # node --test
```

## How features are added

Each feature is a vertical slice in three files. Nothing else needs editing, so features built in
parallel never touch the same file:

| File | Exports | Loaded by |
|---|---|---|
| `routes/<feature>.js` | `export default function register(router, store)` | `server.js`, automatically |
| `public/features/<feature>.js` | `export default { id, screen, title, order, mount(element, ctx) }` | `public/app.js`, automatically: one page per spec screen (`public/screens.json`), each feature a section of the screen it names |
| `tests/<feature>.test.js` | `node:test` tests | `npm test` |

- `router.get/post/put/patch/delete(path, handler)`: paths take `:params`. Handlers get `req` (`params`, `query`, `body`) and `res` (`status()`, `json()`, `error(code, message)`), or simply return the JSON value. Throw `new HttpError(400, 'message')` from `lib/router.js` for client errors. `requireFields(body, [...])` returns a 400 response for missing fields.
- `lib/accounts.js` is the one way to handle sign-in, sessions and the audit trail: `hashPassword`/`verifyPassword`, `startSession`/`sessionUser`/`endSession` (cookie `sid`, users in `store.collection('users')`) and `audit(store, {...})` (`store.collection('audit')`).
- A record is identified by its store `id` everywhere: route parameters (`/api/trays/:id`), references from other records, audit entries and lookups. A human-facing code (TR-00001) is an ordinary field, found with a query (`/api/trays?code=TR-00001`).
- `store.collection('name')` provides `all(filter)`, `get(id)`, `insert(record)`, `update(id, patch)` and `remove(id)`. It persists to `data/db.json`, and tests use a fresh in-memory store.
- The UI helpers in `public/lib/ui.js` are `html` (an escaping template whose results nest; pass arrays of them directly, without `.join('')`), `api.get/post/put/patch/del`, `formData(form)`, `formatDate` and `events` (cross-feature refresh). `ctx.toast(message, 'success'|'error')` shows feedback.
- Tests: `const app = await createApp(); const res = await app.inject('POST', '/api/x', body)` returns `{ status, body }`.
- Styling: use the classes documented at the top of `public/styles.css`.
