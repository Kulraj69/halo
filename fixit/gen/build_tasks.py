"""Build verified bug-fix tasks. Expected outputs come from the reference (unmutated) function: they are
regression expectations, not independently written tests. Visible = first 5 cases, hidden = last 7."""
import ast, json, random, subprocess, sys, tempfile, os, hashlib
sys.path.insert(0, os.path.dirname(__file__))
from mutate import OPS, count_sites, mutate
LIB = json.load(open(os.path.join(os.path.dirname(__file__), "..", "modules", "library.json")))
_extra = os.path.join(os.path.dirname(__file__), "..", "modules", "llm_all.json")
if os.path.exists(_extra) and os.environ.get("USE_LLM", "1") == "1": LIB.update(json.load(open(_extra)))
def split_of(name): return "dev" if int(hashlib.sha1(name.encode()).hexdigest(), 16) % 5 == 0 else "train"
RUNNER = '''
import json, sys
src, name, cases = json.load(open(sys.argv[1]))
ns = {}; exec(src, ns); f = ns[name]; out = []
for c in cases:
    try: out.append(repr(f(*c)))
    except Exception as e: out.append("EXC:" + type(e).__name__)
print(json.dumps(out))
'''
def run(src, name, cases):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as t: json.dump([src, name, cases], t)
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as r: r.write(RUNNER)
    try:
        p = subprocess.run([sys.executable, r.name, t.name], capture_output=True, text=True, timeout=1)
        return json.loads(p.stdout) if p.returncode == 0 else None
    except Exception: return None
    finally: os.unlink(t.name); os.unlink(r.name)
def build(seed, n):
    rng = random.Random(seed); tasks = []; tries = 0
    names = sorted(k for k in LIB if os.environ.get("SPLIT", "all") in ("all", split_of(k)))
    while len(tasks) < n and tries < n * 50:
        tries += 1
        name = rng.choice(names); m = LIB[name]; src, cases = m["src"], m["cases"]
        fn = m.get("func", name); ref = run(src, fn, cases)
        if ref is None: continue
        k_mut = 1 if rng.random() < 0.6 else 2
        bug = src; ok = True; kinds = []
        for _ in range(k_mut):
            op = rng.choice(OPS); sites = count_sites(bug, op)
            if sites == 0: ok = False; break
            new = mutate(bug, op, rng.randrange(sites))
            if new is None: ok = False; break
            bug = new; kinds.append(op.__name__)
        if not ok or bug == ast.unparse(ast.parse(src)): continue
        got = run(bug, fn, cases)
        if got is None: continue
        vis_fail = any(a != b for a, b in zip(ref[:5], got[:5]))
        hid_fail = any(a != b for a, b in zip(ref[5:], got[5:]))
        if not (vis_fail and hid_fail): continue
        tid = hashlib.sha1((name + bug).encode()).hexdigest()[:10]
        if any(t["id"] == tid for t in tasks): continue
        tasks.append({"id": tid, "module": name, "mutations": kinds, "buggy_src": bug, "visible": [cases[:5], ref[:5]], "hidden": [cases[5:], ref[5:]], "func": fn})
    return tasks
if __name__ == "__main__":
    import argparse; ap = argparse.ArgumentParser(); ap.add_argument("--seed", type=int, default=123); ap.add_argument("--n", type=int, default=50); ap.add_argument("--out", default=None)
    a = ap.parse_args(); ts = build(a.seed, a.n)
    print(f"built {len(ts)} tasks, modules={len(set(t['module'] for t in ts))}, 1-mut={sum(len(t['mutations'])==1 for t in ts)}, 2-mut={sum(len(t['mutations'])==2 for t in ts)}")
    if a.out: json.dump(ts, open(a.out, "w"), indent=1)
