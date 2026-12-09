# Eval-only job: full dev split (150 tasks) on a model repo (default SGIHACK/fixit-4b-sft).
# Prints RESULT <tag> dev_pass@1 = ok/n plus per-task failure classes.
import base64, gzip, json, os, re, subprocess, sys, tempfile, time, torch
MODEL = os.environ.get("MODEL", "SGIHACK/fixit-4b-sft")
K = int(os.environ.get("SAMPLE_K", "1"))
SEED = int(os.environ.get("SEED", "0"))
TAG = os.environ.get("TAG", "sft4b")
from huggingface_hub import hf_hub_download
SGI = os.environ["SGI_TOKEN"]
D = json.load(open(hf_hub_download("SGIHACK/fixit-0.5b-data", "data.json", repo_type="dataset", token=SGI)))
dev = D["dev"]
print("dev tasks:", len(dev), flush=True)
t0 = time.time()
torch.manual_seed(SEED)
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
        p = subprocess.run([sys.executable, r.name, t.name], capture_output=True, text=True, timeout=3)
        return json.loads(p.stdout) if p.returncode == 0 else None
    except Exception:
        return None
    finally:
        os.unlink(t.name); os.unlink(r.name)
P = """This Python function has a bug. Visible test cases show the expected outputs (from the correct version).
```python
{src}```
Visible cases (args -> expected repr): {vis}
Think briefly about which statement is wrong, then output the full corrected function in one ```python block."""
from transformers import AutoTokenizer, AutoModelForCausalLM
tok = AutoTokenizer.from_pretrained(MODEL, token=SGI)
tok.padding_side = "left"
model = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.bfloat16, device_map="cuda", token=SGI)
def render(msgs, add_gen=False):
    return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=add_gen, enable_thinking=False)
model.eval()
ok = 0; fails = {"no_code": 0, "hidden_fail": 0, "visible_fail": 0}
B = 16
for i in range(0, len(dev), B):
    batch = dev[i:i+B]
    ps = [render([{"role": "user", "content": P.format(src=t["buggy_src"], vis=json.dumps([[a, e] for a, e in zip(*t["visible"])]))}], add_gen=True) for t in batch]
    enc = tok(ps, return_tensors="pt", padding=True).to("cuda")
    with torch.no_grad():
        if K > 1:
            outs = [model.generate(**enc, max_new_tokens=700, do_sample=True, temperature=0.8, top_p=0.95, num_return_sequences=1) for _ in range(K)]
        else:
            outs = [model.generate(**enc, max_new_tokens=700, do_sample=False)]
    for bi, t in enumerate(batch):
        cands = []
        for o_ in outs:
            txt = tok.decode(o_[bi][enc["input_ids"].shape[1]:], skip_special_tokens=True)
            m = re.findall(r"```python\n(.*?)```", txt, re.S)
            cands.append(m[-1] if m else None)
        chosen = None
        for c in cands:
            if c is None:
                continue
            if run(c, t["func"], t["visible"][0]) == t["visible"][1]:
                chosen = c
                break
        if chosen is None:
            c0 = next((c for c in cands if c is not None), None)
            if c0 is None:
                fails["no_code"] += 1
            else:
                fails["visible_fail"] += 1
            continue
        got = run(chosen, t["func"], t["hidden"][0])
        if got is not None and got == t["hidden"][1]:
            ok += 1
        else:
            fails["hidden_fail"] += 1
print(f"RESULT {TAG} dev_pass@1 = {ok}/{len(dev)} = {ok/len(dev):.3f}", flush=True)
print("FAILCLASSES", json.dumps(fails), flush=True)
print("total secs", time.time() - t0, flush=True)
