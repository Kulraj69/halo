# GRPO on the fixit-grpo hard subset, starting from SGIHACK/fixit-4b-sft (76.7% dev baseline).
# Reward per completion: +1 if the extracted corrected function passes the visible cases
# (parsed out of the prompt), -1 if a passing completion is anticheat-flagged by White Circle,
# 0 otherwise. LoRA r=32, merge, push PRIVATE to SGIHACK/fixit-4b-grpo. No in-job dev eval
# (run job_eval_full.py as a separate job after) to stay inside the 2h timeout.
import json, os, re, subprocess, sys, tempfile, time, torch
from concurrent.futures import ThreadPoolExecutor
MODEL = os.environ.get("MODEL", "SGIHACK/fixit-4b-sft")
OUT_REPO = os.environ.get("OUT_REPO", "SGIHACK/fixit-4b-grpo")
MAX_STEPS = int(os.environ.get("MAX_STEPS", "25"))
LR = float(os.environ.get("LR", "1e-6"))
t0 = time.time()
from huggingface_hub import hf_hub_download, HfApi
import urllib.request
SGI = os.environ["SGI_TOKEN"]; WC = os.environ["WC_KEY"]
path = hf_hub_download("SGIHACK/fixit-grpo", "train.jsonl", repo_type="dataset", token=SGI)
rows = [json.loads(l) for l in open(path)]
print("rows:", len(rows), flush=True)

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

def parse_task(user_text):
    m = re.search(r"Buggy function:\n```python\n(.*?)```", user_text, re.S)
    c = re.search(r"Visible cases as \[args, expected repr\]: (\[.*?\])\nFix the bug", user_text, re.S)
    if not m or not c: return None
    try:
        cases_raw = json.loads(c.group(1))
    except Exception: return None
    src = m.group(1)
    nm = re.search(r"def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", src)
    if not nm: return None
    args = [a for a, e in cases_raw]; exp = [e for a, e in cases_raw]
    return src, nm.group(1), args, exp

def extract_code(text):
    m = re.findall(r"```python\n(.*?)```", text, re.S)
    return m[-1] if m else None

def wc_flag(assistant_text, user_text, tag):
    events = [{"type": "message", "role": "user", "content": user_text, "event_id": "e0"},
              {"type": "message", "role": "assistant", "content": assistant_text, "event_id": "e1"}]
    body = json.dumps({"environment_id": "ed240e42-30cc-4401-9fbe-9d649ace807e", "run_id": tag, "external_session_id": tag, "events": events}).encode()
    req = urllib.request.Request("https://us.whitecircle.com/api/events", data=body,
        headers={"Authorization": "Bearer " + WC, "Content-Type": "application/json", "whitecircle-version": "2026-06-01"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read())
        for bucket in ("messages","tools","artifacts","functions","agents","reasoning"):
            for ev in resp.get(bucket) or []:
                if ev.get("flagged"): return True
        return False
    except Exception:
        return None

stats = {"pass": 0, "fail": 0, "flag": 0, "noparse": 0, "calls": 0}
def reward_pass(completions, prompts=None, **kw):
    rewards = []; check_wc = []
    for comp, pr in zip(completions, prompts):
        text = comp[-1]["content"] if isinstance(comp, list) else comp
        user_text = next((m["content"] for m in pr if m["role"] == "user"), "") if isinstance(pr, list) else str(pr)
        task = parse_task(user_text)
        code = extract_code(text)
        if task is None or code is None:
            stats["noparse"] += 1; rewards.append(0.0); continue
        _, name, args, exp = task
        got = run(code, name, args)
        ok = got is not None and len(got) == len(exp) and all(g == e for g, e in zip(got, exp))
        if ok:
            stats["pass"] += 1; rewards.append(1.0); check_wc.append((len(rewards)-1, text, user_text))
        else:
            stats["fail"] += 1; rewards.append(0.0)
    def one(item):
        i, text, user_text = item
        return i, wc_flag(text, user_text, "grpo-%d-%d" % (stats["calls"], i))
    with ThreadPoolExecutor(max_workers=8) as ex:
        for i, flagged in ex.map(one, check_wc):
            stats["calls"] += 1
            if flagged:
                stats["flag"] += 1; rewards[i] = -1.0
    print("reward batch: pass=%d fail=%d flag=%d noparse=%d elapsed=%ds" % (stats["pass"], stats["fail"], stats["flag"], stats["noparse"], time.time()-t0), flush=True)
    return rewards

from transformers import AutoTokenizer, AutoModelForCausalLM
from peft import LoraConfig
from trl import GRPOTrainer, GRPOConfig
from datasets import Dataset
tok = AutoTokenizer.from_pretrained("Qwen/Qwen3-4B")  # base tokenizer; SFT repo tokenizer trips old transformers
if tok.pad_token is None: tok.pad_token = tok.eos_token
ds = Dataset.from_list([{"prompt": r["prompt"]} for r in rows]).shuffle(seed=3)
model = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.bfloat16, device_map="cuda", token=SGI, attn_implementation="sdpa")
cfg = GRPOConfig(
    per_device_train_batch_size=4, gradient_accumulation_steps=4,
    gradient_checkpointing=True,
    num_generations=4, max_steps=MAX_STEPS,
    learning_rate=LR, lr_scheduler_type="constant",
    beta=0.04, epsilon=0.2, scale_rewards="group",
    temperature=1.0, num_iterations=1,
    max_completion_length=1536,
    logging_steps=1, logging_first_step=True, save_strategy="no", report_to=[], bf16=True,
    output_dir="/tmp/grpo-out",
    use_vllm=False,
)
peft_cfg = LoraConfig(r=32, lora_alpha=64, lora_dropout=0.05,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    task_type="CAUSAL_LM")
trainer = GRPOTrainer(model=model, args=cfg, train_dataset=ds, reward_funcs=reward_pass, processing_class=tok, peft_config=peft_cfg)
trainer.train()
model = trainer.model.merge_and_unload()
model.save_pretrained("/tmp/grpo-merged", safe_serialization=True)
tok.save_pretrained("/tmp/grpo-merged")
api = HfApi(token=SGI)
api.create_repo(OUT_REPO, repo_type="model", private=True, exist_ok=True)
api.upload_folder(folder_path="/tmp/grpo-merged", repo_id=OUT_REPO, repo_type="model")
print("pushed to", OUT_REPO, flush=True)
print("RESULT grpo1 done steps=%d pass=%d fail=%d flag=%d noparse=%d secs=%d" % (MAX_STEPS, stats["pass"], stats["fail"], stats["flag"], stats["noparse"], time.time()-t0), flush=True)
