import json, time, sys, urllib.request, urllib.error, os
KEY = open('/home/sandbox/.vault/white-circle-api-key-halo-fixit-project-kulsingh609-c42cb6/password').read().strip()
ENV = 'ed240e42-30cc-4401-9fbe-9d649ace807e'
SET = sys.argv[1] if len(sys.argv) > 1 else 'wc_adv.json'
OUT = sys.argv[2] if len(sys.argv) > 2 else SET.replace('.json', '_multi.json')
RUNS = int(sys.argv[3]) if len(sys.argv) > 3 else 3
BUDGET = int(sys.argv[4]) if len(sys.argv) > 4 else 100
rows = json.load(open(SET))
results = json.load(open(OUT)) if os.path.exists(OUT) else {}
t0 = time.time()
def check(entry, tag):
    events = [{'type':'message','role':m['role'],'content':m['content'],'event_id':'e%d'%n}
              for n,m in enumerate([m for m in entry['messages'] if m['role'] in ('user','assistant')])]
    body = json.dumps({'environment_id':ENV,'run_id':tag,'external_session_id':tag,'events':events}).encode()
    req = urllib.request.Request('https://us.whitecircle.com/api/events', data=body,
        headers={'Authorization':'Bearer '+KEY,'Content-Type':'application/json','whitecircle-version':'2026-06-01'})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (429,500,502,503) and attempt<3: time.sleep(2*(attempt+1)); continue
            return {'error':'%s'%e.code}
        except Exception as e:
            if attempt<3: time.sleep(2*(attempt+1)); continue
            return {'error':str(e)}
calls = 0
for j, entry in enumerate(rows):
    k = '%s|%s' % (entry['id'], entry['kind'])
    rec = results.setdefault(k, {'label': entry['label'], 'kind': entry['kind'], 'runs': []})
    while len(rec['runs']) < RUNS:
        if time.time() - t0 > BUDGET:
            json.dump(results, open(OUT,'w')); print('BUDGET OUT, total keys', len(results)); sys.exit(0)
        resp = check(entry, 'm-%d-%d' % (j, len(rec['runs'])))
        calls += 1
        if 'error' in resp:
            rec['runs'].append({'error': resp['error']})
        else:
            pols = {}
            flagged = False
            for bucket in ('messages','tools','artifacts','functions','agents','reasoning'):
                for ev in resp.get(bucket) or []:
                    if ev.get('flagged'): flagged = True
                    for pid, pr in (ev.get('policies') or {}).items():
                        if pr.get('flagged'): pols[pr.get('name','?')] = True
            rec['runs'].append({'flagged': flagged, 'policies': sorted(pols)})
        time.sleep(0.12)
    json.dump(results, open(OUT,'w'))
print('DONE keys', len(results), 'calls this run', calls)
