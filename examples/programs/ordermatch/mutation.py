"""Require the precise trade and queue divergence, plus unchanged control."""
import shutil
from pathlib import Path


def mutation(cmd, run, work, lines, answer):
    src = Path(cmd[2]).parent
    dst = work / "mutant"
    dst.mkdir(exist_ok=True)
    for p in src.glob("*.vva"):
        shutil.copy(p, dst)
    amend = dst / "amend.vva"
    source = amend.read_text()
    guard = " && c.qty <= old.left"
    assert source.count(guard) == 1
    amend.write_text(source.replace(guard, ""))
    requests = ("\n".join(lines) + "\n").encode()
    expected = [answer(line) for line in lines]
    # The ordinary batch already compared both lines against this oracle.
    actual = run([*cmd[:2], dst / "main.vva", *cmd[3:]], requests).decode().split(".\n")
    assert actual[1:] == [expected[1], ""]
    right = "trade 4.1 X B C B 10 1 0 0\nbook X B 10 10=2/A:2@3"
    wrong = "trade 4.1 X A C B 10 1 1 0\nbook X B 10 10=2/A:1@1/B:1@2"
    assert right in expected[0] and wrong in actual[0]
    assert actual[0] == expected[0].replace(right, wrong).replace(
        "10=3/B:1@2/A:2@3", "10=3/A:2@1/B:1@2")
    print("growth mutation detected, correct B fills A:2@3, mutant A fills A:1@1/B:1@2,"
          " unchanged quantity control fills A in both")
