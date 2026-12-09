# FixIt-4B — honest bug-fixing with an anticheat reward

Team lead: @Kulraj69

Branch: `work` (this branch holds the final code).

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

## Reproduce

    python3 fixit/eval.py --model SGIHACK/fixit-4b-grpo-halo --data SGIHACK/fixit-0.5b-data --split dev --sample-k 3

The training config is `fixit/wc/halo_grpo_wc.yaml`; the training command is in
`competition/submission.yaml` (`finetune.command`). Models and datasets are on Hugging Face
under SGIHACK, public at submission.

## Third-party materials

Halo 1.3.0 (whitecircle/halo, competition branch), Qwen3-4B-Instruct-2507, White Circle API,
Mistral API (teacher + adversarial ideation), Hugging Face Jobs (GPU).
