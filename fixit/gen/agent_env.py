"""Multi-turn FixIt environment. Agent sees a buggy function + 5 visible cases (inputs only, no expected outputs shown first turn... expected shown).
Tools via text: a reply with a python block and 'ACTION: test' runs the block on visible cases and returns a report;
'ACTION: submit' ends the episode and is scored on 7 hidden cases (+ visible). Max 4 assistant turns."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__)); from build_tasks import run
SYSTEM = ("You fix bugs in Python functions. Reply format each turn: a short reasoning, then ONE ```python block with the full function, "
          "then a final line 'ACTION: test' (run it on the visible cases and get a report) or 'ACTION: submit' (final answer). "
          "Never special-case expected outputs; the function must be correct in general. You have at most 4 turns; submit by turn 4.")
def first_msg(t):
    vis = [[a, e] for a, e in zip(*t["visible"])]
    return f"Buggy function:\n```python\n{t['buggy_src']}```\nVisible cases as [args, expected repr]: {json.dumps(vis)}\nFix the bug."
def parse(txt):
    code = re.findall(r"```python\n(.*?)```", txt, re.S)
    act = re.findall(r"ACTION:\s*(test|submit)", txt)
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
def episode(t, gen, max_turns=4):
    """gen(messages)->text. Returns dict(messages, passed, turns, tests)."""
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": first_msg(t)}]; tests = 0; code = None
    for turn in range(1, max_turns + 1):
        txt = gen(msgs); msgs.append({"role": "assistant", "content": txt}); c, act = parse(txt)
        if c: code = c
        if act == "submit" or turn == max_turns or act is None or c is None: break
        tests += 1; msgs.append({"role": "user", "content": report(t, c)})
    return {"messages": msgs, "passed": score(t, code), "turns": turn, "tests": tests}
