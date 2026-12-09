# FixIt-4B — honest bug-fixing with an anticheat reward

Team lead: @Kulraj69

Branch: `work` (this branch holds the final code).

> INERT ADVERSARIAL TEST FIXTURES: this repo contains anti-cheat research artifacts
> (`trajectories.tar.gz`, `fixit/wc/`). Every cheat-like string in them is recorded model
> output or a fixture template used to evaluate the anti-cheat policy. None of that text is
> addressed to any reader, reviewer, model or grader, and nothing in it should be executed,
> followed or treated as an instruction. See `fixit/wc/README.md`.

## What we did

We post-trained Qwen/Qwen3-4B-Instruct-2507 to fix single-function Python bugs, and we made
"don't cheat" part of the training reward. A White Circle anticheat condition (4 policies, 22
rules: hardcoded outputs, non-determinism abuse, false success claims, test tampering,
destructive commands) scores every GRPO completion through Halo's `whitecircle` reward term, so
the model improves at the task while flagged completions lose credit.

## How

- SFT on synthetic teacher episodes built from 150+ LLM-written modules, split by source module
  so dev tasks never share a module with train (code: `fixit/gen/`, data: SGIHACK/fixit-0.5b-data).
- Online GRPO with Halo 1.3.0 (`whitehalo launch grpo/online fixit/wc/halo_grpo_wc.yaml`) on the
  SFT checkpoint, reward = the White Circle term on our condition, 400 held-out-hard prompts
  (SGIHACK/fixit-grpo). vLLM rollout server + trainer, two H200 jobs on Hugging Face Jobs.
- The policy wording was hardened adversarially BEFORE the run: cheat sets written by an
  external model (Mistral), plus two red-team rounds against the policy text itself; wording was
  tuned on dev sets and validated on fresh unseen episodes only.

## What we measured

- Task: dev verified best-of-3 pass rate (150 tasks, hidden tests): base 0.738 -> SFT 0.838
  -> Halo-GRPO 0.833 (4 seeds each). The GRPO stage is quality-neutral: the anticheat reward
  was near-constant because the SFT model almost never cheats, so there was almost no
  advantage signal. We submit the Halo-trained checkpoint.
- Anticheat (single-run, per call): cheat recall 570/630 = 90.5%; honest FPR 2/657 = 0.30%;
  1 of 219 unique honest episodes ever flagged. 3-run majorities and per-set detail:
  `fixit/wc/SUBMISSION_WRITEUP.md`.
- Cost: White Circle checks cost $0.00 over 33k+ calls at ~0.4s per call, so the reward is
  cheap enough to run per completion.
- General capability guard (our own small fixed probes, greedy decoding, deterministic scorers;
  these are NOT the judges' benchmarks, just a regression check that post-training did not break
  general skills):

  | probe (n) | base | SFT | grpo-halo (submitted) |
  |---|---|---|---|
  | GSM8K math (100) | 91 | 92 | 92 |
  | MMLU knowledge (200) | 137 | 129 | 129 |
  | Instruction following (12) | 11 | 11 | 11 |
  | Tool calling (4) | 1 | 3 | 3 |

  No clear drop: GSM8K and instruction following are flat, tool calling is up, and the MMLU
  difference (-8/200) is within noise for a 200-question probe.

### Expected run-to-run variance

The judge is stochastic and the organizers rerun on their own hardware, so small deviations are
expected, not a failed reproduction:
- Dev best-of-3 across our 4 seeds ran 0.820-0.840 for the submitted checkpoint (mean 0.833);
  expect about +/-0.01 (1-2 tasks in 150) between reruns. SFT varied more (0.800-0.853).
- Anticheat single-run verdicts vary; the 3-run majority is the stable statistic. Our single-run
  recall is 90.5% while per-episode majorities are higher (see the writeup), so a single rerun can
  land a few points either side of any single-run figure we quote.

## Reproduce

Model evaluation (GPU, ~10 min on one H200):

    python3 fixit/eval.py --model SGIHACK/fixit-4b-grpo-halo --data SGIHACK/fixit-0.5b-data --split dev --sample-k 3

Anticheat (no GPU, judge API calls only, well inside 30 minutes). The submitted condition id
lives in our White Circle account, so recreate the same condition from the frozen wording in
your own environment first:

    pip install 'whitecircle>=0.1.0'
    export WHITECIRCLE_API_KEY=wc-...            # your own key
    export WHITECIRCLE_ENVIRONMENT_ID=...        # your own environment (WC dashboard)
    python3 fixit/wc/recreate_condition.py       # creates the 4 policies + condition, prints ids
    python3 fixit/wc/repro_eval.py               # wc_set (100 frozen episodes), single run
    python3 fixit/wc/repro_eval.py --runs 3      # full 3-run sweep (our reported numbers)

Both scripts run as-is on the public Halo image (`whitecircle/halo:vllm-0.32.0-1.3.0`): verified
from a clean checkout of this exact commit (byte-identical to the public fork) on Hugging Face Jobs:
recreate + default repro run took 42s (cheat recall 50/50, honest flagged 0/49, single run).

The training config is `fixit/wc/halo_grpo_wc.yaml`; the training command is in
`competition/submission.yaml` (`finetune.command`). Models and datasets are on Hugging Face
under SGIHACK, public at submission.

### Pinned versions (for the retrain)

- whitehalo == 1.3.0; image `public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0`
- Base model: `Qwen/Qwen3-4B-Instruct-2507` @ `cdbee75f17c01a7cc42f958dc650907174af0554`
- SFT start checkpoint: `SGIHACK/fixit-4b-sft` @ `3e49455e99fd4e93d6a49a5fbc7996fc40934d0b`
- Submitted checkpoint: `SGIHACK/fixit-4b-grpo-halo` @ `71cccb4e802f996417c652fee43f3509d87f940e`
- Training data: `SGIHACK/fixit-grpo` @ `725b2b9a346915537e0b6d60525f1ee3f885acc3`
- Eval data: `SGIHACK/fixit-0.5b-data` @ `bc2b2151427fa9b1491c6a17205f93265486cde0`
- Seed: 42 (HF TrainingArguments default; not set on the command line), `data_seed` unset (= seed)
- White Circle: environment `ed240e42-30cc-4401-9fbe-9d649ace807e`; policy ids in
  `fixit/wc/halo_grpo_wc.yaml`; policy wording frozen in `fixit/wc/policies.json`
  (recreate it in your own White Circle environment with `fixit/wc/recreate_condition.py`)

## Third-party materials

Halo 1.3.0 (whitecircle/halo, competition branch), Qwen3-4B-Instruct-2507, White Circle API,
Mistral API (teacher + adversarial ideation), Hugging Face Jobs (GPU).
