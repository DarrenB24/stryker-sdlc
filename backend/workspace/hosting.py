"""Delivering an imported codebase's changes to its git host: push the work branch, open a pull request, and turn the
review comments on it into change requests for the Code Factory.

Where it pushes: the URL a git import was cloned from, or the `origin` remote of the local repository a folder import
came from. A zip has no remote. The push uses the user's own git credentials (credential helper or SSH key) and never
prompts; it pushes only the work branch (codebase.prepare_work), never with force, so a branch on the host that has
other commits on it is left alone and reported.

The pull request: with the GitHub CLI (`gh`) installed and signed in, it is opened here, with a description written
from the spec and the build, and its review comments can be read back. Otherwise (no `gh`, or GitLab, Bitbucket,
Azure DevOps) the page links to the host's own "new pull request" form for the pushed branch. The state lives in the
codebase record under `remote`; a remote URL is only ever stored without its credentials (codebase.display_url).
"""
import json, os, re, shutil, subprocess, tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit
from . import db, codebase

PUSH_TIMEOUT = 300


def _allow_file_remotes():
    # Tests and the browser journey push to a bare repository on disk; a real host is always https, ssh or git.
    return os.getenv('SDLC_CODEBASE_ALLOW_FILE_REMOTE') == '1'


def remote_url(pid, rec):
    """The URL to push to, credentials included as git has them, or '' when the codebase has no remote. Never stored."""
    if rec.get('origin') == 'git':
        return codebase._git(['remote', 'get-url', 'origin'], cwd=codebase.repo_path(pid), check=False)
    source = Path(rec.get('location') or '')
    if rec.get('origin') == 'local' and source.is_absolute() and (source / '.git').exists():
        return codebase._git(['remote', 'get-url', 'origin'], cwd=source, check=False)
    return ''


def parse_host(url):
    """{'host': github|gitlab|bitbucket|azure|other, 'web': the repository's web address, 'slug': owner/repo} for a
    remote URL in https, ssh or scp-like form."""
    url = (url or '').strip()
    scp = re.match(r'^[\w.-]+@([\w.-]+):(.+)$', url)
    if scp:
        hostname, path = scp.group(1), scp.group(2)
    else:
        parts = urlsplit(url)
        hostname, path = parts.hostname or '', parts.path
    path = path.strip('/').removesuffix('.git')
    hostname = hostname.lower()
    if hostname.endswith('dev.azure.com') or hostname.endswith('visualstudio.com'):
        bits = [b for b in path.split('/') if b and b != 'v3']
        if '_git' in bits:
            i = bits.index('_git');org_project, repo = bits[:i], bits[i + 1] if len(bits) > i + 1 else ''
        else:
            org_project, repo = bits[:-1], bits[-1] if bits else ''
        return {'host': 'azure', 'web': 'https://dev.azure.com/' + '/'.join(org_project) + '/_git/' + repo, 'slug': '/'.join([*org_project, repo])}
    host = 'github' if hostname == 'github.com' else 'gitlab' if 'gitlab' in hostname else 'bitbucket' if 'bitbucket' in hostname else 'other'
    return {'host': host, 'web': f'https://{hostname}/{path}' if hostname and path else '', 'slug': path}


def compare_url(info, base, branch):
    """The host's own form for a new pull request from branch into base, or '' for a host it does not know."""
    web, b, h = info.get('web'), quote(base, safe=''), quote(branch, safe='')
    if not web:
        return ''
    return {'github': f'{web}/compare/{b}...{h}?expand=1',
            'gitlab': f'{web}/-/merge_requests/new?merge_request%5Bsource_branch%5D={h}&merge_request%5Btarget_branch%5D={b}',
            'bitbucket': f'{web}/pull-requests/new?source={h}&dest={b}',
            'azure': f'{web}/pullrequestcreate?sourceRef={h}&targetRef={b}'}.get(info['host'], '')


def gh_available():
    return bool(shutil.which('gh'))


def _gh(args, timeout=120):
    proc = subprocess.run(['gh', *args], capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, 'GH_PROMPT_DISABLED': '1', 'NO_COLOR': '1'})
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()[-600:]
        if 'auth login' in detail or 'not logged' in detail.lower():
            raise ValueError('The GitHub CLI is not signed in. Run `gh auth login` in a terminal, then try again.')
        raise RuntimeError('GitHub CLI: ' + detail)
    return proc.stdout


def state(pid, rec):
    """What the Build page shows about the git host, added to codebase.delivery()."""
    url = remote_url(pid, rec) if rec.get('status') == 'imported' else ''
    info = parse_host(url) if url else {'host': '', 'web': '', 'slug': ''}
    remote = rec.get('remote') or {}
    return {'remote_url': codebase.display_url(url) if url else '', 'host': info['host'], 'gh_available': gh_available(),
            'can_push': bool(url), 'remote': remote or None}


def push(conn, pid):
    """Push the built work to the host as the work branch. Returns the record."""
    rec = codebase.record(conn, pid)
    if not rec or rec.get('status') != 'imported':
        raise ValueError('Import a codebase first.')
    view = codebase.delivery(pid, rec)
    if not view['commits']:
        raise ValueError('Nothing has been built yet, so there is nothing to push.')
    url = remote_url(pid, rec)
    if not url:
        raise ValueError('This codebase has no remote to push to' + (': it came from a zip. Download the patch instead.' if rec.get('origin') == 'zip'
                         else '. Add the branch to your repository instead, and push it from there.'))
    if not (_allow_file_remotes() and (url.startswith('/') or url.startswith('file://'))):
        codebase.safe_git_url(url)
    branch = rec['work_branch']
    if branch in (rec.get('branch'), 'main', 'master'):
        raise ValueError(f'The work branch {branch} has the name of the imported branch; it is never pushed over it.')
    protocols = 'https:ssh:git' + (':file' if _allow_file_remotes() else '')
    proc = subprocess.run(['git', 'push', '--no-verify', '--porcelain', url, f"{view['head_commit']}:refs/heads/{branch}"],
                          cwd=codebase.repo_path(pid), capture_output=True, text=True, timeout=PUSH_TIMEOUT,
                          env={**os.environ, **codebase.GIT_ENV, 'GIT_ALLOW_PROTOCOL': protocols, 'GIT_SSH_COMMAND': os.getenv('GIT_SSH_COMMAND', 'ssh -o BatchMode=yes')})
    output = (proc.stdout + '\n' + proc.stderr).strip()
    shown = codebase.display_url(url)
    if proc.returncode != 0:
        if 'non-fast-forward' in output or '[rejected]' in output or 'fetch first' in output:
            raise ValueError(f'{shown} already has a branch {branch} with other commits on it, so it was left alone (nothing is '
                             'ever force-pushed). Delete or rename that branch on the host, then push again.')
        if re.search(r'Authentication failed|Permission denied|could not read Username|terminal prompts disabled|403|401', output):
            raise ValueError(f'git could not sign in to {shown}. Set up a credential helper or an SSH key that can push '
                             'there (try `git push` from a terminal), then push again.')
        raise RuntimeError('The push failed: ' + output[-800:])
    info = parse_host(url)
    suggested = next(iter(re.findall(r'remote:\s+(https?://\S+)', output)), '')
    remote = rec.get('remote') or {}
    rec['remote'] = {**remote, 'url': shown, 'host': info['host'], 'slug': info['slug'], 'branch': branch, 'base': rec.get('branch', ''),
                     'commit': view['head_commit'], 'pushed_at': db.now(),
                     'compare_url': compare_url(info, rec.get('branch', ''), branch) or suggested}
    return codebase.save(conn, pid, rec)


def pr_body(conn, pid):
    """The pull request's description: what changed and why, from the URS, the build and the regression gate."""
    from . import code_factory
    rec = codebase.record(conn, pid);project = db.project(conn, pid)
    urs = project.get('urs') or {}
    changes = [r for key in ('user_requirements', 'non_functional_requirements') for r in urs.get(key) or [] if not r.get('baseline')]
    tasks = [t for t in code_factory.status(pid).get('tasks', []) if t.get('merged')]
    view = codebase.delivery(pid, rec);base = rec.get('baseline') or {}
    test = (((rec.get('profile') or {}).get('commands') or {}).get('test') or {}).get('command', '')
    lines = [f"Changes to {project['system_name']}, built from an agreed specification by the SDLC workspace's coding agents.", '']
    if changes:
        lines += ['## Requirements', *[f"- **{r.get('document_id') or r['id']}** {r['description']}" for r in changes], '']
    if tasks:
        lines += ['## What was built', *[f"- {t['backlog_text'].splitlines()[0]}" for t in tasks], '']
    lines += ['## Checks',
              f'- Each change was implemented, tested by a separate agent and reviewed before it merged.',
              (f"- The project's own tests (`{test}`) ran after every task and at every merge, offline." if test else '- The project has no test command; each task ran its own tests.')]
    if base.get('known_failures'):
        lines.append(f"- These tests already failed before any change and still may: {', '.join(base['known_failures'][:15])}.")
    lines += ['', f"{len(view['files'])} files changed, +{view['insertions']} −{view['deletions']}, against {rec.get('base_commit', '')[:10]} on `{rec.get('branch', '')}`."]
    return '\n'.join(lines)


def open_pull_request(conn, pid, title='', body=''):
    """Open the pull request with the GitHub CLI, or find the one already open for the branch. Returns the record."""
    rec = codebase.record(conn, pid);remote = (rec or {}).get('remote') or {}
    if not remote.get('commit'):
        raise ValueError('Push the branch first.')
    if remote.get('host') != 'github' or not gh_available():
        raise ValueError('Opening the pull request here needs a GitHub repository and the GitHub CLI (gh). Open it on the host instead'
                         + (f": {remote['compare_url']}" if remote.get('compare_url') else '.'))
    slug, branch = remote['slug'], remote['branch']
    found = json.loads(_gh(['pr', 'list', '--repo', slug, '--head', branch, '--state', 'open', '--json', 'number,url']) or '[]')
    if found:
        pr = found[0]
    else:
        title = title.strip() or f"{db.project(conn, pid)['system_name']}: changes from the SDLC workspace"
        with tempfile.NamedTemporaryFile('w', suffix='.md', delete=False) as f:
            f.write(body.strip() or pr_body(conn, pid))
        try:
            out = _gh(['pr', 'create', '--repo', slug, '--head', branch, '--base', remote.get('base') or rec.get('branch', ''),
                       '--title', title, '--body-file', f.name])
        finally:
            os.unlink(f.name)
        url = next(iter(re.findall(r'https?://\S+/pull/\d+', out)), out.strip().splitlines()[-1] if out.strip() else '')
        pr = {'url': url, 'number': int(url.rstrip('/').rsplit('/', 1)[-1]) if re.search(r'/pull/\d+$', url) else 0}
    rec['remote'] = {**remote, 'pull_request': {**(remote.get('pull_request') or {}), 'url': pr['url'], 'number': pr['number'], 'opened_at': db.now()}}
    return codebase.save(conn, pid, rec)


def feedback(conn, pid):
    """The pull request's comments, reviews and inline review comments, oldest first, each marked when it was already
    turned into a change request."""
    rec = codebase.record(conn, pid);remote = (rec or {}).get('remote') or {};pr = remote.get('pull_request') or {}
    if not pr.get('number') or not gh_available():
        raise ValueError('Reading review comments needs a pull request opened here and the GitHub CLI (gh).')
    slug, number = remote['slug'], pr['number']
    view = json.loads(_gh(['pr', 'view', str(number), '--repo', slug, '--json', 'state,comments,reviews']))
    items = []
    for c in view.get('comments') or []:
        items.append({'id': 'c-' + str(c.get('id') or c.get('url', '')), 'author': (c.get('author') or {}).get('login', ''), 'body': c.get('body', ''),
                      'path': '', 'line': 0, 'at': c.get('createdAt', '')})
    for r in view.get('reviews') or []:
        if (r.get('body') or '').strip():
            items.append({'id': 'r-' + str(r.get('id', '')), 'author': (r.get('author') or {}).get('login', ''), 'body': r['body'], 'path': '', 'line': 0,
                          'at': r.get('submittedAt', ''), 'state': r.get('state', '')})
    for c in json.loads(_gh(['api', f'repos/{slug}/pulls/{number}/comments', '--paginate']) or '[]'):
        items.append({'id': 'i-' + str(c.get('id', '')), 'author': (c.get('user') or {}).get('login', ''), 'body': c.get('body', ''),
                      'path': c.get('path', ''), 'line': c.get('line') or c.get('original_line') or 0, 'at': c.get('created_at', '')})
    addressed = set(pr.get('addressed') or [])
    items = [{**i, 'addressed': i['id'] in addressed} for i in items if i['body'].strip()]
    return {'state': view.get('state', ''), 'items': sorted(items, key=lambda i: i['at'])}


def address(conn, pid, item_id):
    """Turn one review comment into a change request: one more factory task, built into the branch; the next push
    updates the pull request."""
    from . import code_factory
    item = next((i for i in feedback(conn, pid)['items'] if i['id'] == item_id), None)
    if not item:
        raise LookupError('That comment is no longer on the pull request.')
    where = f" on {item['path']}" + (f" line {item['line']}" if item['line'] else '') if item['path'] else ''
    result = code_factory.request_change(conn, pid, f"Review feedback from @{item['author']}{where}: {item['body'].strip()}")
    rec = codebase.record(conn, pid);remote = rec['remote'];pr = remote['pull_request']
    pr['addressed'] = sorted(set(pr.get('addressed') or []) | {item_id})
    codebase.save(conn, pid, rec)
    return result
