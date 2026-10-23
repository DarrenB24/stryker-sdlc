// A small Express-style router on node:http, so the app needs no npm packages.
//   router.get('/api/items/:id', (req, res) => res.json(store.collection('items').get(req.params.id)))
// req: { method, path, params, query, body, headers, cookies }   body is the parsed JSON request body (or {});
//      headers are lower-cased; cookies are parsed from the Cookie header.
// res: { status(code), json(body), send(text, type), error(code, message), header(name, value) }   error() sends {error};
//      header('Set-Cookie', ...) may be called more than once.
// A handler may be async. A thrown HttpError(code, message) becomes that response; anything else is a 500.

export class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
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

// Runs one request through the router and returns { status, headers, body } - used by the HTTP
// server and by app.inject() in tests, so both exercise exactly the same code path.
export async function dispatch(router, { method, path, query = {}, body = {}, headers = {} }) {
  const response = { status: 200, headers: { 'content-type': 'application/json; charset=utf-8' }, body: null, sent: false };
  const res = {
    header(name, value) {
      const key = String(name).toLowerCase();
      if (key === 'set-cookie') response.headers[key] = [...[].concat(response.headers[key] || []), value];
      else response.headers[key] = String(value);
      return res;
    },
    status(code) { response.status = code; return res; },
    json(value) { response.body = value === undefined ? null : value; response.sent = true; return res; },
    send(text, type = 'text/plain; charset=utf-8') { response.headers['content-type'] = type; response.body = String(text); response.sent = true; return res; },
    error(code, message) { response.status = code; response.body = { error: message }; response.sent = true; return res; },
  };
  const found = router.match(method, path);
  if (!found) {
    const allowed = router.allowed(path);
    if (allowed.length) return { status: 405, headers: response.headers, body: { error: `Method ${method} not allowed. Use ${allowed.join(', ')}.` } };
    return { status: 404, headers: response.headers, body: { error: `No route for ${method} ${path}` } };
  }
  const lower = Object.fromEntries(Object.entries(headers || {}).map(([k, v]) => [k.toLowerCase(), v]));
  const req = { method, path, params: found.params, query, body: body ?? {}, headers: lower, cookies: parseCookies(lower.cookie) };
  try {
    const returned = await found.route.handler(req, res);
    if (!response.sent && returned !== undefined) res.json(returned);
    if (!response.sent) res.status(response.status === 200 ? 204 : response.status).json(null);
  } catch (err) {
    if (err instanceof HttpError) return { status: err.status, headers: response.headers, body: { error: err.message } };
    console.error(err);
    return { status: 500, headers: response.headers, body: { error: 'Internal server error' } };
  }
  return { status: response.status, headers: response.headers, body: response.body };
}

// { name: value } from a Cookie header ("a=1; b=2").
export function parseCookies(header = '') {
  const cookies = {};
  for (const part of String(header || '').split(';')) {
    const at = part.indexOf('=');
    if (at > 0) cookies[part.slice(0, at).trim()] = decodeURIComponent(part.slice(at + 1).trim());
  }
  return cookies;
}

// Throws HttpError(400) unless every named field is present (not undefined, null or blank text).
export function requireFields(body, fields) {
  const missing = fields.filter(name => body?.[name] === undefined || body?.[name] === null || String(body[name]).trim() === '');
  if (missing.length) throw new HttpError(400, `Missing required field${missing.length > 1 ? 's' : ''}: ${missing.join(', ')}`);
}
