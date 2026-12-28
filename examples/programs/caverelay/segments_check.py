from pathlib import Path
from tempfile import TemporaryDirectory

from plan_check import exhaustive
from resume_check import snapshot
from season_check import SOURCE, compare


def segments(target, run):
    args = "11 - - 4 2048 8192 ???? ????"
    head = 8
    raw, reply = snapshot(args, head)
    lines = raw.replace("frontier1 ", "frontier2 relay1 16 ").splitlines()
    expected, n = [], 1
    for line in lines:
        if line.startswith("via "):
            if n % 16 == 0:
                expected.append(f"page {n//16}")
            n += 1
        expected.append(line)
    text = "\n".join(expected) + "\n"
    assert "page 1\n" in text
    result = exhaustive("plan " + args)[0]
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        pack, file = root / "pack", root / "frontier"
        pack.write_text(SOURCE)
        compare(run(root, ["segment " + args + f" {head}"], 2), [reply])
        assert file.read_text() == text
        go = "continue " + args
        compare(run(root, [go]), [f"repeated {head} {result}"])
        bad = ["E resume 0 mismatch"]
        for old, new in [("via 1 ", "via 0 "), ("relay1 16", "relay2 16"), ("page 1", "page 2")]:
            assert old in text
            file.write_text(text.replace(old, new, 1))
            compare(run(root, [go]), bad)
        file.write_text(text)
        compare(run(root, [go.replace("8192", "8191")]), bad)
        pack.write_text(SOURCE.replace("0020 1000", "3020 1000"))
        compare(run(root, [go]), bad)
        pack.write_text(SOURCE)
        versions = ["1024 4096", "1025 4097", "2049 8192", "2048 8193"]
        compare(run(root, ["segment " + args.replace("2048 8192", v) + " 0" for v in versions]),
                ["paused 0 1", "paused 0 1", "E segment 5 number", "E segment 6 number"])
    print("segmented frontier", n, "nodes,", head, "repeated expansions, 5 mutations, 4 bounds")
