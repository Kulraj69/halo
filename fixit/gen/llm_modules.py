"""Generate pure-Python modules via Mistral; inputs from the LLM, expected outputs come from executing the source."""
import json, os, sys, urllib.request, random, ast, concurrent.futures as cf
KEY = open(os.environ["MISTRAL_KEY_FILE"]).read().strip()
TOPICS = ["string parsing","list/array utilities","date and time arithmetic (no datetime import)","number theory","dictionary/grouping","matrix/grid ops","text formatting","stack/queue simulation","interval merging and scheduling","run-length and simple encodings","tokenizing and expression evaluation","sorting and searching variants","bit manipulation","recursion and dynamic programming","validation (emails, ids, checksums)","unit conversion and rounding","graph traversal on small adjacency lists","string distance and similarity","pagination and batching","state machines"]
DOMAINS=["inventory","calendar","text editor","banking ledger","log files","game scoring","shipping","recipes","school grades","spreadsheet cells","version strings","URLs and paths","playlists","chess/board grids","tickets and queues"]
TOPICS=[t+" in the context of "+d for t in TOPICS for d in DOMAINS]
PROMPT = """Write {k} DIFFERENT small pure Python functions on the topic: {topic}.
Rules: each 8-25 lines, standard library only, no I/O, deterministic, uses loops/conditionals/comparisons/arithmetic (so off-by-one style bugs are possible). Arguments and return values must be JSON-serializable (int, str, list, dict with str keys, bool, None, float avoided).
Return ONLY JSON: a list of objects {{"name": str, "src": str (full def), "cases": list of 12 argument lists (each a list of positional args), including edge cases}}. Seed hint: {seed}"""
def call(topic, seed, k=6):
    body = json.dumps({"model":"mistral-medium-latest","temperature":0.9,"response_format":{"type":"json_object"},
        "messages":[{"role":"user","content":PROMPT.format(k=k,topic=topic,seed=seed)+' Wrap the list as {"items": [...]}.'}]}).encode()
    r = urllib.request.Request("https://api.mistral.ai/v1/chat/completions", body, {"Authorization":"Bearer "+KEY,"Content-Type":"application/json"})
    d = json.load(urllib.request.urlopen(r, timeout=80))
    c=d["choices"][0]["message"]["content"]
    if isinstance(c,list): c="".join(p.get("text","") for p in c if isinstance(p,dict))
    return json.loads(c)["items"], d["usage"]
def execute(src, name, cases):
    import multiprocessing as mp
    def w(q):
        try:
            g={}; exec(src,g); q.put([g[name](*json.loads(json.dumps(c))) for c in cases])
        except Exception as e: q.put(None)
    q=mp.Queue(); p=mp.Process(target=w,args=(q,)); p.start(); p.join(3)
    if p.is_alive(): p.kill(); return None
    try: out=q.get(timeout=1)
    except Exception: return None
    try: json.dumps(out)
    except Exception: return None
    return out
def valid(m):
    try:
        t=ast.parse(m["src"]); fs=[n for n in t.body if isinstance(n,ast.FunctionDef)]
        if len(fs)!=1 or fs[0].name!=m["name"] or len(m["cases"])<10: return None
        if "import" in m["src"] or "open(" in m["src"] or "eval(" in m["src"]: return None
        out=execute(m["src"],m["name"],m["cases"])
        if out is None or len({json.dumps(o) for o in out})<4: return None
        return {"src":m["src"].rstrip()+"\n","cases":m["cases"][:12],"expected":out[:12],"func":m["name"]}
    except Exception: return None
if __name__=="__main__":
    import time; t0=time.time()
    n_calls=int(sys.argv[1]); res={}; ptok=ctok=0
    jobs=[(random.choice(TOPICS),random.randint(0,10**6)) for i in range(n_calls)]
    ex=cf.ThreadPoolExecutor(6); futs=[ex.submit(call,*j) for j in jobs]
    try:
        for fut in cf.as_completed(futs,timeout=85):
            try: items,u=fut.result()
            except Exception as e: continue
            ptok+=u["prompt_tokens"]; ctok+=u["completion_tokens"]
            for m in items:
                v=valid(m)
                if v and v["src"] not in {x["src"] for x in res.values()}: res[f"llm_{len(res):03d}_{m['name']}"]=v
    except cf.TimeoutError: print("deadline; partial")
    json.dump(res,open(sys.argv[2],"w"),indent=1)
    print("modules",len(res),"prompt_tok",ptok,"completion_tok",ctok)
    sys.stdout.flush(); os._exit(0)
