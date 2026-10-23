// A small Express-style router on node:http, so the app needs no npm packages.
//   router.get('/api/items/:id', (req, res) => res.json(store.collection('items').get(req.params.id)))
// req: { method, path, params, query, body, sessionId }   body is the parsed JSON request body (or {}).
// res: { status(code), json(body), send(text, type), header(key, value), error(status, code, message, fields?) }
// A handler may be async. A thrown HttpError(status, code, message, fields?) becomes that response; anything else is a 500.
// Every error response follows the schema {error:{code,message,fields?}} (DEC-006).

export class HttpError extends Error {
  constructor(status, code, message, fields) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

function compile(pattern) {
  const keys = [];
  const source = pattern
    .replace(/\/+$/, '')
    .replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    .replace(/:(\w+)/g, (_, key) => {
      keys.push(key);
      return '([^/]+)';
    });
  return { regex: new RegExp('^' + (source || '') + '/?$'), keys };
}

export function createRouter() {
  const routes = [];
  const add = method => (pattern, handler) => {
    routes.push({ method, ...compile(pattern), pattern, handler });
    return router;
  };
  const router = {
    routes,
    get: add('GET'),
    post: add('POST'),
    put: add('PUT'),
    patch: add('PATCH'),
    delete: add('DELETE'),
    match(method, path) {
      for (const route of routes) {
        if (route.method !== method) continue;
        const found = route.regex.exec(path);
        if (found) {
          const params = {};
          route.keys.forEach((key, i) => { params[key] = decodeURIComponent(found[i + 1]); });
          return { route, params };
        }
      }
      return null;
    },
    allowed(path) {
      return routes.filter(route => route.regex.test(path)).map(route => route.method);
    },
  };
  return router;
}

function errorBody(code, message, fields) {
  return { error: fields ? { code, message, fields } : { code, message } };
}

// Runs one request through the router and returns { status, headers, body } - used by the HTTP
// server and by app.inject() in tests, so both exercise exactly the same code path.
export async function dispatch(router, { method, path, query = {}, body = {}, sessionId = null }) {
  const response = { status: 200, headers: { 'content-type': 'application/json; charset=utf-8' }, body: null, sent: false };
  const res = {
    status(code) { response.status = code; return res; },
    json(value) { response.body = value === undefined ? null : value; response.sent = true; return res; },
    send(text, type = 'text/plain; charset=utf-8') { response.headers['content-type'] = type; response.body = String(text); response.sent = true; return res; },
    header(key, value) { response.headers[key] = value; return res; },
    error(status, code, message, fields) { response.status = status; response.body = errorBody(code, message, fields); response.sent = true; return res; },
  };
  const found = router.match(method, path);
  if (!found) {
    const allowed = router.allowed(path);
    if (allowed.length) return { status: 405, headers: response.headers, body: errorBody('METHOD_NOT_ALLOWED', `Method ${method} not allowed. Use ${allowed.join(', ')}.`) };
    return { status: 404, headers: response.headers, body: errorBody('NOT_FOUND', `No route for ${method} ${path}`) };
  }
  const req = { method, path, params: found.params, query, body: body ?? {}, sessionId };
  try {
    const returned = await found.route.handler(req, res);
    if (!response.sent && returned !== undefined) res.json(returned);
    if (!response.sent) res.status(response.status === 200 ? 204 : response.status).json(null);
  } catch (err) {
    if (err instanceof HttpError) return { status: err.status, headers: response.headers, body: errorBody(err.code, err.message, err.fields) };
    console.error(err);
    return { status: 500, headers: response.headers, body: errorBody('INTERNAL_ERROR', 'Internal server error') };
  }
  return { status: response.status, headers: response.headers, body: response.body };
}

// Throws HttpError(400, 'MISSING_FIELDS', ...) unless every named field is present (not undefined, null or blank text).
export function requireFields(body, fields) {
  const missing = fields.filter(name => body?.[name] === undefined || body?.[name] === null || String(body[name]).trim() === '');
  if (missing.length) throw new HttpError(400, 'MISSING_FIELDS', `Missing required field${missing.length > 1 ? 's' : ''}: ${missing.join(', ')}`, missing);
}
