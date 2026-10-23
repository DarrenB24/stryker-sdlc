# Scoops Reviews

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
| `public/features/<feature>.js` | `export default { id, title, order, mount(element, ctx) }` | `public/app.js`, automatically (one tab per feature) |
| `tests/<feature>.test.js` | `node:test` tests | `npm test` |

- `router.get/post/put/patch/delete(path, handler)`: paths take `:params`. Handlers get `req` (`params`, `query`, `body`, `sessionId`) and `res` (`status()`, `json()`, `header(key, value)`, `error(status, code, message, fields?)`), or simply return the JSON value. Throw `new HttpError(status, code, message, fields?)` from `lib/router.js` for client errors; every error response is shaped `{error:{code,message,fields?}}`. `requireFields(body, [...])` throws a 400 `MISSING_FIELDS` error for missing fields.
- `lib/auth.js` provides server-side session helpers (`createSession`, `requireSession`, `requireStaff`, `deleteSession`, `isStaffEmail`) backed by the `sessions` collection and the `staff.config.json` allowlist. Protected routes read `req.sessionId`, which `server.js` extracts from the `sessionId` cookie.
- `store.collection('name')` provides `all(filter)`, `get(id)`, `insert(record)`, `update(id, patch)` and `remove(id)`. It persists to `data/db.json`, and tests use a fresh in-memory store.
- The UI helpers in `public/lib/ui.js` are `html` (an escaping template whose results nest; pass arrays of them directly, without `.join('')`), `api.get/post/put/patch/del`, `formData(form)`, `formatDate` and `events` (cross-feature refresh). `ctx.toast(message, 'success'|'error')` shows feedback.
- Tests: `const app = await createApp(); const res = await app.inject('POST', '/api/x', body, sessionId)` returns `{ status, headers, body }`. `sessionId` is optional and maps to the `sessionId` cookie.
- Styling: use the classes documented at the top of `public/styles.css`.
