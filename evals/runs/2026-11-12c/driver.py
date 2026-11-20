"""Nov 12 (b): SterileTrack, TrainTrack, ServiceDesk end to end on main ec4593b (hardened spec, escalations answered,
route check, acceptance on Sonnet, widest-wave limit): upload, grill-down (recommended answers), functional spec, interface, Part A score, then the builds queued
one at a time in that order. Specs run in parallel."""
import json, subprocess, sys, threading, time, urllib.request
from pathlib import Path
RUN = Path(__file__).parent
DB = RUN / 'data' / 'workspace.sqlite3'
A = 'http://127.0.0.1:8837/api'
REPO = '/Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-merge'
APPS = {'steriletrack': 'SterileTrack', 'traintrack': 'TrainTrack', 'servicedesk': 'ServiceDesk'}
OUT = RUN / 'pids.json'
lock = threading.Lock()
pids = {}

def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(A + path, data=data, method=method, headers={'Content-Type': 'application/json'} if data else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b'null')

def log(*a):
    with lock:
        print(time.strftime('%H:%M:%S'), *a, flush=True)

def wait(pid, kind, limit=6 * 3600):
    end = time.time() + limit
    while time.time() < end:
        try:
            jobs = [j for j in call('GET', f'/projects/{pid}/context')['jobs'] if j['kind'] == kind]
        except Exception:
            time.sleep(20); continue
        if jobs and jobs[0]['status'] in ('completed', 'failed', 'interrupted', 'cancelled'):
            return jobs[0]
        time.sleep(20)
    return {'status': 'timeout'}

def spec(key):
    pid = call('POST', '/projects', {'system_name': f'{APPS[key]} (Nov 12c, hardened spec)'})['id']
    with lock:
        pids[key] = pid
        OUT.write_text(json.dumps(pids, indent=1))
    up = subprocess.run(['curl', '-s', '-F', f'file=@{REPO}/evals/samples/{key}/urs.md;type=text/markdown', f'{A}/projects/{pid}/urs/import'],
                        capture_output=True, text=True).stdout
    u = json.loads(up)['urs']; log(key, pid, 'imported', len(u['user_requirements']), 'URs', len(u['non_functional_requirements']), 'NFRs')
    call('PUT', f'/projects/{pid}/constraints', {'modules': {'stack': 'node-builtin', 'frontend': 'vanilla-modules', 'data_storage': 'json-file',
         'auth': 'email-password-sessions', 'deployment': 'local', 'compliance': '', 'coding_standards': 'vertical-slices', 'architecture': 'node-web', 'other': ''}})
    call('POST', f'/projects/{pid}/grill'); time.sleep(5)
    j = wait(pid, 'grill'); log(key, 'grill', j['status'], (j.get('error') or '')[:200])
    log(key, 'accepted', call('POST', f'/projects/{pid}/grill/accept-recommended'))
    call('POST', f'/projects/{pid}/functional-spec', {}); time.sleep(5)
    j = wait(pid, 'functional_spec'); log(key, 'spec', j['status'], (j.get('error') or '')[:200])
    time.sleep(10)
    j = wait(pid, 'interface_spec'); log(key, 'interface', j['status'], (j.get('error') or '')[:200])
    log(key, 'spec questions accepted', call('POST', f'/projects/{pid}/grill/accept-recommended'))
    sys.path.insert(0, REPO)
    from evals import loaders, run as evrun
    urs_, spec_, _ = loaders.load_from_db(DB, pid, None)
    rep = evrun.evaluate(urs_, spec_, None, json.load(open(f'{REPO}/evals/golden/{key}.json')), None, execute=False)['spec']
    c = {x['id']: x for x in rep['checks']}
    import sqlite3 as _sq
    calls=_sq.connect(DB).execute("select json_extract(usage,'$.calls') from jobs where project_id=? and kind='functional_spec' order by created_at desc limit 1",(pid,)).fetchone()[0]
    trimmed=sum('no requirement, answer or decision asks for' in a for a in spec_.get('assumptions') or [])
    log(key, 'spec model calls', calls, '| rules trimmed', trimmed)
    log(key, 'PART A', rep['score'], 'gates failed', rep['gates']['failed'], 'A11', c['A11']['status'], c['A11'].get('failures'))

for _ in range(90):
    try:
        call('GET', '/health'); break
    except Exception:
        time.sleep(2)
threads = [threading.Thread(target=spec, args=(k,)) for k in APPS]
for t in threads:
    t.start(); time.sleep(3)
for t in threads:
    t.join()
log('specs done')
