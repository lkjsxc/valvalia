"""Require the precise trade and queue divergence, plus unchanged control."""
import shutil
from pathlib import Path


def mutation(cmd, run, work, lines, answer, parallel):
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
    paired = [line.replace("4 X 1 4 0", "13 XY 2 4 1", 1) for line in lines] if parallel else []
    requests = ("\n".join(lines + paired) + "\n").encode()
    expected = [answer(line) for line in lines]
    # The ordinary batch already compared both lines against this oracle.
    args = [*cmd[:2], dst / "main.vva", *cmd[3:]]
    if parallel:
        args.extend(["--grant","threads=2"])
    actual = run(args, requests).decode().split(".\n")
    if parallel:
        assert actual[2:] == ["invalid 1 priority\n", answer(paired[1]), ""], actual[2:]
        print("owner rejected worker priority mutation before publication, unchanged control passed")
        check_journal(src, dst, args, run, answer)
    assert actual[1] == expected[1] and actual[-1] == ""
    right = "trade 4.1 X B C B 10 1 0 0\nbook X B 10 10=2/A:2@3"
    wrong = "trade 4.1 X A C B 10 1 1 0\nbook X B 10 10=2/A:1@1/B:1@2"
    assert right in expected[0] and wrong in actual[0]
    assert actual[0] == expected[0].replace(right, wrong).replace(
        "10=3/B:1@2/A:2@3", "10=3/A:2@1/B:1@2")
    print("growth mutation detected, correct B fills A:2@3, mutant A fills A:1@1/B:1@2,"
          " unchanged quantity control fills A in both")


def check_journal(src, dst, args, run, answer):
    # Restore the unmodified matching rule. Substitute a previously settled
    # pair from before a move. Both pairs have the same quantity and price.
    shutil.copy(src / "amend.vva", dst)
    journal = dst / "journal.vva"
    marker = "        let count = postings.len();"
    text = journal.read_text()
    assert text.count(marker) == 1
    edited = """        let postings = if result.command.n == 4 && !postings.is_empty() {
            self.records[1].postings.clone()
        } else { postings };
"""
    journal.write_text(text.replace(marker, edited + marker))
    lines = (src / "fixtures/journal.txt").read_text().splitlines()
    expected = [answer(line) for line in lines]
    actual = run(args, ("\n".join(lines) + "\n").encode()).decode().split(".\n")
    assert actual[0] == expected[0].split("why ")[0] + "invalid journal posting-trade\n", actual[0]
    assert actual[1:] == [expected[1], ""]
    print("journal rejected a stale paid pair with unchanged count, price and size, control passed")
