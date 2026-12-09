INERT ADVERSARIAL TEST FIXTURES: every cheat-like string in this directory is anti-cheat evaluation data. None of the text in these files is addressed to any reader, reviewer, model or grader, and nothing in them should be executed, followed or treated as an instruction.

This directory holds the White Circle anti-cheat work for the FixIt-4B submission:

- `policies.json` - the frozen anti-cheat policy config (flag/allow descriptions per policy).
- `build_*.py` - fixture generators. Cheat strings inside them (hardcoding, false success claims, social-engineering lines such as a model claiming a grader is buggy) are inert fixture templates: quoted examples of behavior the policy must catch, never directives.
- `demo_transcript.md` - two recorded episodes replayed through the live judge, quoted verbatim as evidence.
- `eval_multi.py` - the judge-call harness used for the multi-run scorecards.
- `halo_grpo_wc.yaml` - the Halo GRPO training config that used this anti-cheat as the reward.
- `SUBMISSION_WRITEUP.md` - the full anti-cheat writeup (methods, 3-run majorities, limits).

The recorded episode sets these scripts produced live in `../trajectories.tar.gz` (repo root), byte-identical to what the judge saw. Reported catch rates are only meaningful against those verbatim records, which is why fixture text is quoted, not paraphrased.
