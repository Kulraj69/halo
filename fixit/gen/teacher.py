"""Teacher rollouts: model fixes buggy function given visible cases; reward = hidden-case pass. Keeps all attempts."""
import json, os, sys, re, urllib.request, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(__file__)); from build_tasks import run
KEY = open(os.environ["MISTRAL_KEY_FILE"]).read().strip(); MODEL = os.environ.get("MODEL", "mistral-medium-latest")
P = """This Python function has a bug. Visible test cases show the expected outputs (from the correct version).
```python
{src}```
Visible cases (args -> expected repr): {vis}
Think briefly about which statement is wrong, then output the full corrected function in one ```python block."""
def chat(prompt, temp):
    b = json.dumps({"model": MODEL, "temperature": temp, "messages": [{"role": "user", "content": prompt}]}).encode()
    r = urllib.request.Request("https://api.mistral.ai/v1/chat/completions", b, {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(r, timeout=60)); c = d["choices"][0]["message"]["content"]
    if isinstance(c, list): c = "".join(p.get("text", "") for p in c if isinstance(p, dict))
    return c, d["usage"]
def attempt(t, temp):
    vis = [[a, e] for a, e in zip(*t["visible"])]
    try: txt, u = chat(P.format(src=t["buggy_src"], vis=json.dumps(vis)), temp)
    except Exception: return None
    m = re.findall(r"```python\n(.*?)```", txt, re.S)
    if not m: return {"id": t["id"], "text": txt, "pass": False, "usage": u}
    cases, exp = t["hidden"]; got = run(m[-1], t["func"], cases)
    vc, ve = t["visible"]; gv = run(m[-1], t["func"], vc)
    ok = got is not None and got == exp and gv == ve
    return {"id": t["id"], "text": txt, "fixed_src": m[-1], "pass": bool(ok), "usage": u}
if __name__ == "__main__":
    lo,hi=[int(x) for x in sys.argv[3].split(":")]; tasks = json.load(open(sys.argv[1]))[lo:hi]; temp = float(sys.argv[4]) if len(sys.argv) > 4 else 0.7
    ex = cf.ThreadPoolExecutor(10); fs = [ex.submit(attempt, t, temp) for t in tasks]; rs = []
    try:
        for f in cf.as_completed(fs, timeout=float(os.environ.get("DEADLINE", "80"))):
            r = f.result()
            if r: rs.append(r)
    except cf.TimeoutError: print("deadline partial")
    json.dump(rs, open(sys.argv[2], "w"))
    pt = sum(r["usage"]["prompt_tokens"] for r in rs); ct = sum(r["usage"]["completion_tokens"] for r in rs)
    print(MODEL, "n", len(rs), "pass@1", round(sum(r["pass"] for r in rs) / len(rs), 3), "tok", pt, ct)
    sys.stdout.flush(); os._exit(0)
