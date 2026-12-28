"""Prove that the DFA witness distinguishes a lossy state identity."""
from pathlib import Path
import re
import shutil
import subprocess


def check(cc, engine, ir, temp):
    scratch = temp / "wrong"
    scratch.mkdir()
    for module in Path(__file__).resolve().parent.glob("*.vva"):
        shutil.copyfile(module, scratch / module.name)
    target = scratch / "dfa.vva"
    source = target.read_text()
    sort = "        pcs.sort_unstable();"
    key = "state.pcs == pcs"
    if source.count(sort) != 1 or source.count(key) != 1:
        raise AssertionError("state interning changed")
    truncated = "state.pcs[..state.pcs.len().min(4)] == pcs[..pcs.len().min(4)]"
    target.write_text(source.replace(sort, "").replace(key, truncated))

    pattern, text = "(a|b)*abbbb", "ababbbb"
    wanted = str(bool(re.search(pattern, text))).lower()
    if wanted != "true":
        raise AssertionError("positive control changed")
    for source, dfa in [(ir, wanted), (scratch / "main.vva", "false")]:
        cmd = [cc, "run", source, "--engine", engine, "--grant", "args", "--grant", "out",
               "--grant", f"files={scratch}", "--", "--table",
               "bool", pattern, text, "dfa", pattern, text]
        result = subprocess.check_output(cmd, timeout=120)
        if result != f"{wanted}\n{dfa}\n".encode():
            raise AssertionError((source, wanted, dfa, result))
    print(f"{engine} {pattern} {text} re=true simulation=true DFA=true truncated DFA=false")
    return 2
