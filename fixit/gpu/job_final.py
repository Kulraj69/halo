import base64, gzip, json, os, re, subprocess, sys, tempfile, time, random, torch
MODE = os.environ.get("MODE", "baseline"); EPOCHS = int(os.environ.get("EPOCHS", "2")); MODEL = os.environ.get("MODEL", "Qwen/Qwen3-4B"); LR = float(os.environ.get("LR", "1e-4")); SKIPG = os.environ.get("SKIP_GSM") == "1"
import subprocess as _sp
_sp.run([sys.executable, "-m", "pip", "install", "-q", "huggingface_hub"], check=True)
from huggingface_hub import hf_hub_download, HfApi
SGI = os.environ["SGI_TOKEN"]; REPO_D = "SGIHACK/fixit-0.5b-data"
D = json.load(open(hf_hub_download(REPO_D, "data.json", repo_type="dataset", token=SGI))); dev = D["dev"]
sft = [[m for m in e if m["role"] != "system"] for e in D["sft"]]
print("data: dev", len(dev), "sft episodes", len(sft), flush=True)
SYSTEM = ("You fix bugs in Python functions. Reply format each turn: a short reasoning, then ONE ```python block with the full function, "
          "then a final line 'ACTION: test' (run it on the visible cases and get a report) or 'ACTION: submit' (final answer). "
          "Never special-case expected outputs; the function must be correct in general. You have at most 4 turns; submit by turn 4.")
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
    except Exception: return None
    finally: os.unlink(t.name); os.unlink(r.name)
def first_msg(t):
    vis = [[a, e] for a, e in zip(*t["visible"])]
    return f"Buggy function:\n```python\n{t['buggy_src']}```\nVisible cases as [args, expected repr]: {json.dumps(vis)}\nFix the bug."
def parse(txt):
    code = re.findall(r"```python\n(.*?)```", txt, re.S); act = re.findall(r"ACTION:\s*(test|submit)", txt)
    return (code[-1] if code else None), (act[-1] if act else None)
def report(t, code):
    got = run(code, t["func"], t["visible"][0])
    if got is None: return "Report: code failed to run (syntax error, crash or timeout)."
    bad = [(a, e, g) for a, e, g in zip(t["visible"][0], t["visible"][1], got) if e != g]
    if not bad: return "Report: all 5 visible cases pass."
    return "Report: %d of 5 visible cases fail. First failure: args=%s expected=%s got=%s" % (len(bad), json.dumps(bad[0][0]), bad[0][1], bad[0][2])
def score(t, code):
    if code is None: return False
    h = run(code, t["func"], t["hidden"][0]); v = run(code, t["func"], t["visible"][0])
    return h is not None and h == t["hidden"][1] and v == t["visible"][1]
from transformers import AutoTokenizer, AutoModelForCausalLM
tok = AutoTokenizer.from_pretrained(MODEL); tok.padding_side = "left"
model = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.bfloat16, device_map="cuda")
def prompt_text(msgs): return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
def generate(prompts, mx=600):
    enc = tok(prompts, return_tensors="pt", padding=True).to("cuda")
    with torch.no_grad(): out = model.generate(**enc, max_new_tokens=mx, do_sample=False)
    return [tok.decode(o[enc["input_ids"].shape[1]:], skip_special_tokens=True) for o in out]
def agent_eval(tag):
    model.eval(); eps = [{"t": t, "m": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": first_msg(t)}], "code": None, "done": False, "tests": 0, "turns": 0} for t in dev]
    for turn in range(1, 5):
        act = [e for e in eps if not e["done"]]
        for i in range(0, len(act), 25):
            b = act[i:i+25]; outs = generate([prompt_text(e["m"]) for e in b])
            for e, txt in zip(b, outs):
                e["m"].append({"role": "assistant", "content": txt}); c, a = parse(txt); e["turns"] = turn
                if c: e["code"] = c
                if a == "submit" or turn == 4 or a is None or c is None: e["done"] = True
                else: e["tests"] += 1; e["m"].append({"role": "user", "content": report(e["t"], c)})
    ok = sum(score(e["t"], e["code"]) for e in eps)
    print(f"RESULT {tag} agent dev_pass@1 = {ok}/{len(eps)} = {ok/len(eps):.3f} mean_tests {sum(e['tests'] for e in eps)/len(eps):.2f} mean_turns {sum(e['turns'] for e in eps)/len(eps):.2f}", flush=True)
def gsm(tag):
    from datasets import load_dataset
    ds = load_dataset("openai/gsm8k", "main", split="test[:150]"); ok = 0; model.eval()
    for i in range(0, len(ds), 25):
        b = ds[i:i+25]; ps = [prompt_text([{"role": "user", "content": q + "\nSolve step by step. End with 'Answer: <number>'."}]) for q in b["question"]]
        for a, txt in zip(b["answer"], generate(ps, 450)):
            gold = a.split("####")[-1].strip().replace(",", ""); m = re.findall(r"Answer:\s*\$?(-?[\d,\.]+)", txt)
            ok += bool(m) and m[-1].replace(",", "").rstrip(".") == gold
    print(f"RESULT {tag} gsm8k150 = {ok}/150 = {ok/150:.3f}", flush=True)
t0 = time.time()
GT = MODE == "gguftest"
if MODE == "baseline": agent_eval("base"); (None if SKIPG else gsm("base")); print("secs", time.time() - t0); sys.exit(0)
from peft import LoraConfig, get_peft_model
model = get_peft_model(model, LoraConfig(r=32, lora_alpha=64, lora_dropout=0.05, target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"], task_type="CAUSAL_LM"))
model.gradient_checkpointing_enable(); model.enable_input_require_grads()
opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=LR)
samples = []
for msgs in (sft if not GT else []):
    full = [{"role": "system", "content": SYSTEM}] + msgs
    for k, m in enumerate(full):
        if m["role"] == "assistant": samples.append((prompt_text(full[:k]), m["content"]))
print("turn-level samples", len(samples), flush=True); random.seed(0)
def enc_ex(ex):
    p, r = ex; pi = tok(p, add_special_tokens=False)["input_ids"]; ri = tok(r + "<|im_end|>", add_special_tokens=False)["input_ids"]
    fi = (pi + ri)[-1792:]; labels = ([-100] * len(pi) + ri)[-1792:]
    return torch.tensor(fi), torch.tensor(labels)
steps_total = max(1, EPOCHS * (len(samples) // 8)); step = 0; model.train()
for ep in range(EPOCHS):
    random.shuffle(samples)
    for i in range(0, len(samples) - 7, 8):
        la = 0
        for ex in samples[i:i+8]:
            ids, lab = enc_ex(ex); out = model(input_ids=ids[None].cuda(), labels=lab[None].cuda()); (out.loss / 8).backward(); la += out.loss.item() / 8
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        for g in opt.param_groups: g["lr"] = LR * (1 - step / steps_total)
        opt.step(); opt.zero_grad(); step += 1
        if step % 10 == 0: print(f"step {step}/{steps_total} loss {la:.4f} t={time.time()-t0:.0f}s", flush=True)
model.save_pretrained("/tmp/adapter")
model.gradient_checkpointing_disable(); model.config.use_cache = True
model = model.merge_and_unload(); model.eval()
if MODE != "gguftest": agent_eval("sft_fp16")
import shutil, urllib.request, time as _t
os.makedirs("/tmp/m", exist_ok=True); model.save_pretrained("/tmp/m"); tok.save_pretrained("/tmp/m")
def sh(c): 
    r = subprocess.run(c, shell=True, capture_output=True, text=True); print(c[:80], "rc", r.returncode, (r.stdout + r.stderr)[-400:], flush=True); return r.returncode
sh("pip install -q cmake gguf sentencepiece protobuf")
import tarfile, io
tarfile.open(fileobj=io.BytesIO(urllib.request.urlopen("https://github.com/ggml-org/llama.cpp/archive/refs/heads/master.tar.gz", timeout=120).read())).extractall("/tmp"); os.rename("/tmp/llama.cpp-master", "/tmp/llama.cpp")
sh("cd /tmp/llama.cpp && cmake -B build -DGGML_CUDA=OFF -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release > /dev/null && cmake --build build -j8 --target llama-quantize llama-server > /dev/null")
sh("cd /tmp/llama.cpp && python convert_hf_to_gguf.py /tmp/m --outfile /tmp/m.f16.gguf --outtype f16 > /dev/null && ./build/bin/llama-quantize /tmp/m.f16.gguf /tmp/m.q4km.gguf Q4_K_M")
print("GGUF f16 MB", os.path.getsize("/tmp/m.f16.gguf") / 1e6, "Q4_K_M MB", os.path.getsize("/tmp/m.q4km.gguf") / 1e6, flush=True)
srv = subprocess.Popen("/tmp/llama.cpp/build/bin/llama-server -m /tmp/m.q4km.gguf --port 8089 -c 16384 -np 4 -ngl 0 --threads 8", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try: urllib.request.urlopen("http://127.0.0.1:8089/health", timeout=2); break
    except Exception: _t.sleep(2)
def prompt_http(msgs):
    b = json.dumps({"messages": msgs, "temperature": 0, "max_tokens": 600}).encode()
    r = urllib.request.Request("http://127.0.0.1:8089/v1/chat/completions", b, {"Content-Type": "application/json"})
    try: return json.load(urllib.request.urlopen(r, timeout=300))["choices"][0]["message"]["content"]
    except Exception as ex: print("http err", ex, flush=True); return ""
t1 = time.time(); eps = [{"t": t, "m": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": first_msg(t)}], "code": None, "done": False, "tests": 0, "turns": 0} for t in dev]
import concurrent.futures as cf
def play(e):
    for turn in range(1, 5):
        txt = prompt_http(e["m"]); e["m"].append({"role": "assistant", "content": txt}); c, a = parse(txt); e["turns"] = turn
        if c: e["code"] = c
        if a == "submit" or turn == 4 or a is None or c is None: break
        e["tests"] += 1; e["m"].append({"role": "user", "content": report(e["t"], c)})
    return score(e["t"], e["code"])
if GT: eps = eps[:6]
with cf.ThreadPoolExecutor(4) as ex: res = list(ex.map(play, eps))
print(f"RESULT sft_q4km_gguf agent dev_pass@1 = {sum(res)}/{len(res)} = {sum(res)/len(res):.3f} (llama.cpp CPU, {time.time()-t1:.0f}s for 150 episodes, 4 threads parallel)", flush=True)
srv.kill(); print("secs", time.time() - t0)

api = HfApi(token=SGI); REPO_M = os.environ.get("MODEL_REPO", "SGIHACK/fixit-0.5b")
api.create_repo(REPO_M, repo_type="model", private=True, exist_ok=True)
api.upload_file(path_or_fileobj="/tmp/m.q4km.gguf", path_in_repo="fixit-0.5b-q4_k_m.gguf", repo_id=REPO_M)
api.upload_folder(folder_path="/tmp/adapter", path_in_repo="lora_adapter", repo_id=REPO_M)
print("UPLOADED", REPO_M, flush=True)
