#!/usr/bin/env python3
"""Recreate the FixIt-4B anticheat condition in YOUR OWN White Circle environment.

The submitted condition id is not reproducible for anyone but us: it lives in our
White Circle account. This script rebuilds the same condition from the frozen policy
wording in `policies.json` (this directory), in your account, and prints the new ids.

Usage:
    pip install 'whitecircle>=0.1.0'          # already present in the whitehalo launch env
    export WHITECIRCLE_API_KEY=wc-...          # your own key (wc- = us, wceu- = eu)
    export WHITECIRCLE_ENVIRONMENT_ID=...      # your environment (White Circle dashboard)
    python3 fixit/wc/recreate_condition.py

It creates 4 policies (12 flag rules + 10 allow rules from policies.json) and one
condition named "anticheat" that selects them in your environment, then prints:
    environment_id, policy_ids, condition_id
Put those into your Halo GRPO config's whitecircle reward term (see
fixit/wc/halo_grpo_wc.yaml for the shape) or into repro_eval.py --environment.
"""
import argparse, json, os, sys

from whitecircle import WhiteCircle
from whitecircle.types.shared import Rule


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name-suffix", default="",
                    help="appended to each policy name (useful when the same account already has them)")
    args = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    frozen = json.load(open(os.path.join(here, "policies.json")))["anticheat"]
    client = WhiteCircle()  # reads WHITECIRCLE_API_KEY / WHITECIRCLE_ENVIRONMENT_ID / region
    env = os.environ.get("WHITECIRCLE_ENVIRONMENT_ID") or getattr(client, "environment_id", None)
    if not env:
        sys.exit("Set WHITECIRCLE_ENVIRONMENT_ID to your environment id (White Circle dashboard).")

    policy_ids = []
    for p in frozen:
        rules = [Rule.flag(t) for t in p.get("flagged_content", [])]
        rules += [Rule.allow(t) for t in p.get("allowed_content", [])]
        pol = client.policies.create(name=p["name"] + args.name_suffix, rules=rules)
        policy_ids.append(pol.id)
        print("policy created:", pol.id, "-", p["name"] + args.name_suffix, flush=True)

    cond = client.conditions.create(
        name="anticheat" + args.name_suffix,
        description="Selects the anti-cheat policy set for Halo fixit runs",
        environment_ids=[env],
        policy_ids=policy_ids,
    )
    out = {"environment_id": env, "policy_ids": policy_ids, "condition_id": cond.id}
    print("RESULT " + json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
