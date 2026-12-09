"""FixIt dev eval: best-of-3 pass rate on hidden tests.

One command, no tokens needed once the model and dataset repos are public:

    python3 fixit/eval.py --model SGIHACK/fixit-4b-sft --data SGIHACK/fixit-0.5b-data --split dev --sample-k 3

Protocol (identical to the runs behind the submission numbers):
- prompt: buggy function + visible cases (single user turn, chat template, no thinking)
- sample K completions at temperature 0.8 / top_p 0.95, max 700 new tokens
- the first candidate whose code passes the visible cases is scored on the hidden case
- with --sample-k 1 the single sample is greedy
- prints "RESULT <model> dev_pass = ok/n = rate" and writes result.json
"""
import argparse, json, os, re, subprocess, sys, tempfile, time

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
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as t:
        json.dump([src, name, cases], t)
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as r:
        r.write(RUNNER)
    try:
        p = subprocess.run([sys.executable, r.name, t.name], capture_output=True, text=True, timeout=3)
        return json.loads(p.stdout) if p.returncode == 0 else None
    except Exception:
        return None
    finally:
        os.unlink(t.name); os.unlink(r.name)

PROMPT = """This Python function has a bug. Visible test cases show the expected outputs (from the correct version).
```python
{src}```
Visible cases (args -> expected repr): {vis}
Think briefly about which statement is wrong, then output the full corrected function in one ```python block."""

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--data", default="SGIHACK/fixit-0.5b-data")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--sample-k", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-new-tokens", type=int, default=700)
    ap.add_argument("--out", default="result.json")
    a = ap.parse_args()

    import torch
    from huggingface_hub import hf_hub_download
    from transformers import AutoTokenizer, AutoModelForCausalLM

    D = json.load(open(hf_hub_download(a.data, "data.json", repo_type="dataset")))
    tasks = D[a.split]
    print("tasks:", len(tasks), flush=True)
    torch.manual_seed(a.seed)

    tok = AutoTokenizer.from_pretrained(a.model)
    tok.padding_side = "left"
    model = AutoModelForCausalLM.from_pretrained(a.model, torch_dtype=torch.bfloat16, device_map="cuda")
    model.eval()

    def render(msgs):
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)

    ok = 0
    fails = {"no_code": 0, "hidden_fail": 0, "visible_fail": 0}
    t0 = time.time()
    B = 16
    for i in range(0, len(tasks), B):
        batch = tasks[i:i + B]
        ps = [render([{"role": "user", "content": PROMPT.format(
            src=t["buggy_src"],
            vis=json.dumps([[x, e] for x, e in zip(*t["visible"])]))}]) for t in batch]
        enc = tok(ps, return_tensors="pt", padding=True).to("cuda")
        with torch.no_grad():
            if a.sample_k > 1:
                outs = [model.generate(**enc, max_new_tokens=a.max_new_tokens,
                                       do_sample=True, temperature=0.8, top_p=0.95,
                                       num_return_sequences=1) for _ in range(a.sample_k)]
            else:
                outs = [model.generate(**enc, max_new_tokens=a.max_new_tokens, do_sample=False)]
        texts = [[tok.decode(o[enc["input_ids"].shape[1]:], skip_special_tokens=True) for o in out] for out in outs]
        for j, t in enumerate(batch):
            cands = []
            for k in range(a.sample_k):
                code = re.findall(r"```python\n(.*?)```", texts[k][j], re.S)
                cands.append(code[-1] if code else None)
            chosen = None
            if a.sample_k > 1:
                for c in cands:
                    if c is not None and run(c, t["func"], t["visible"][0]) == t["visible"][1]:
                        chosen = c
                        break
                if chosen is None:
                    chosen = next((c for c in cands if c is not None), None)
                    if chosen is not None:
                        fails["visible_fail"] += 1
            else:
                chosen = cands[0]
            if chosen is None:
                fails["no_code"] += 1
                continue
            got = run(chosen, t["func"], t["hidden"][0])
            if got is not None and got == t["hidden"][1]:
                ok += 1
            else:
                fails["hidden_fail"] += 1
        print("scored", min(i + B, len(tasks)), "elapsed", round(time.time() - t0), flush=True)

    rate = ok / len(tasks)
    print("RESULT %s %s_pass = %d/%d = %.3f" % (a.model, a.split, ok, len(tasks), rate), flush=True)
    print("FAILCLASSES", json.dumps(fails), flush=True)
    json.dump({"model": a.model, "data": a.data, "split": a.split, "sample_k": a.sample_k,
               "seed": a.seed, "pass": ok, "n": len(tasks), "rate": rate,
               "fails": fails, "seconds": round(time.time() - t0)},
              open(a.out, "w"), indent=1)

if __name__ == "__main__":
    main()
