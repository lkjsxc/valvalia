from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from duo_check import connect, scripted
from oracle import Board
from season_check import compare, trace


def policies(here, target, compiler, emit, engine, timeout):
    mission = "M 4 1 5 0 4 2 4 0002 1000"
    initial = Board(mission)
    # B west collides with A east. Wait and east are compatible and tied.
    table = "1x1x0xxxxxxx"
    for before, rank in [(True, table), (False, table), (False, "xxxx0xxxxxxx"),
                         (False, "-"), (False, "xxx")]:
        with TemporaryDirectory(dir=target) as tmp, ExitStack() as stack:
            root = Path(tmp)
            (root / "pack").write_text(f"relay1\n11 Drift 0 1 - {mission}\n")
            sample = "deadline - 1" if before else "deadline"
            ir = scripted(here, root, emit,
                          f"    if frames == 4 {{ {sample} }} else {{ deadline - 2 }}")
            proc, peers, _, replies, send = connect(stack, compiler, ir, engine, root, timeout)
            send(0, "host 11")
            send(1, "delegate 1 1 " + rank)
            send(0, "order 1 0 1 2")
            response = {"-": "manual", "xxx": "E delegate 3 length"}.get(rank, "armed")
            expected = [f"1 0 - - {initial.record()} 1", response, "await 1"]
            human = "order 1 1 1 2"
            if before:
                send(1, human)
                send(0, "quit")
                expected += [trace(initial, [(2, 2)])[1][1], "closed"]
                fatal = ""
            else:
                peers[1].sendall((human + "\n").encode())
                possible = [(int(t, 12), i) for i, t in enumerate(rank)
                            if t not in "x-" and initial.advance((2, i))[1] == 3]
                if possible:
                    choice = min(possible)[1]
                    assert choice == 0
                    fatal = "fallback " + trace(initial, [(2, choice)])[1][1] + "\n"
                else:
                    fatal = "E peer 0 timeout\n"
            out, err = proc.communicate(timeout=timeout)
            assert proc.returncode == 0 and out.decode() == fatal, (out, err, fatal)
            compare(replies, expected)
            image = (root / "turn").read_text()
            if before or fatal.startswith("fallback"):
                assert (" 1 0 2 2 S 1 " if before else " 1 0 2 0 S 1 ") in image
            else:
                assert " 1 1 - - S 0 " in image
    print("5 policy schedules, incompatible choice, tied ranks, timely human and refusal")


def roster(here, target, compiler, emit, engine, timeout):
    # Both policies stay armed across messages. A can transfer its last
    # charge to a stranded B. At equal weights B must instead prefer wait.
    for missing, floor, expected in [(0, 0, (7, 0)), (0, 1, None), (1, 0, (0, 0))]:
        energy = 0 if missing == 0 else 1
        mission = f"M 4 1 5 0 1 1 {energy} 0002 0100"
        initial = Board(mission)
        with TemporaryDirectory(dir=target) as tmp, ExitStack() as stack:
            root = Path(tmp)
            (root / "pack").write_text(f"relay1\n11 Drift 0 1 - {mission}\n")
            ir = scripted(here, root, emit, "    if frames == 5 { deadline } else { deadline - 1 }")
            proc, peers, _, replies, send = connect(stack, compiler, ir, engine, root, timeout)
            send(0, "host 11")
            send(0, f"delegate 1 0 xxxxxxx0xxxx {floor}")
            send(1, "delegate 1 1 0x0xxxxxxxxx 0")
            send(1-missing, f"order 1 {1-missing} 1 0")
            peers[missing].sendall(b"sync\n")
            out, err = proc.communicate(timeout=timeout)
            compare(replies, [f"1 0 - - {initial.record()} 1", "armed", "armed", f"await {missing}"])
            want = "E peer 0 timeout" if expected is None else "fallback " + trace(initial, [expected])[1][1]
            assert not proc.returncode and out.decode() == want + "\n", (out, err, want)
    print("two stored partners, tie, exact transfer and reserve refusal")
