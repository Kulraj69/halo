import json, os, sys, urllib.request, concurrent.futures as cf, time
sys.path.insert(0, os.path.dirname(__file__)); from agent_env import episode
KEY = open(os.environ["MISTRAL_KEY_FILE"]).read().strip(); MODEL = os.environ.get("MODEL", "mistral-medium-latest"); TEMP = float(os.environ.get("TEMP", "0.8")); U = [0, 0]
def gen(msgs):
    b = json.dumps({"model": MODEL, "temperature": TEMP, "messages": msgs}).encode()
    r = urllib.request.Request("https://api.mistral.ai/v1/chat/completions", b, {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(r, timeout=60)); c = d["choices"][0]["message"]["content"]
    if isinstance(c, list): c = "".join(p.get("text", "") for p in c if isinstance(p, dict))
    U[0] += d["usage"]["prompt_tokens"]; U[1] += d["usage"]["completion_tokens"]; return c
def one(t):
    try: r = episode(t, gen); r["id"] = t["id"]; return r
    except Exception as e: return None
if __name__ == "__main__":
    lo, hi = [int(x) for x in sys.argv[3].split(":")]; tasks = json.load(open(sys.argv[1]))[lo:hi]
    ex = cf.ThreadPoolExecutor(10); fs = [ex.submit(one, t) for t in tasks]; rs = []
    try:
        for f in cf.as_completed(fs, timeout=float(os.environ.get("DEADLINE", "90"))):
            if f.result(): rs.append(f.result())
    except cf.TimeoutError: print("deadline partial")
    json.dump(rs, open(sys.argv[2], "w"))
    n = len(rs); print(MODEL, "n", n, "pass@1", round(sum(r["passed"] for r in rs) / max(n, 1), 3), "mean_tests", round(sum(r["tests"] for r in rs) / max(n, 1), 2), "mean_turns", round(sum(r["turns"] for r in rs) / max(n, 1), 2), "tok", U)
    sys.stdout.flush(); os._exit(0)
