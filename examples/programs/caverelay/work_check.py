"""Compare disjoint replay slots with the sequential Board implementation."""
from pathlib import Path
import random
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time

from history_check import RUNS
from season_check import compare, decode, levels, trace
from view_check import refuse

SEED = 422030
CAVE = "M 4 1 5 0 3 3 3 0020 1000"


def attempts(copies):
    rng = random.Random(SEED)
    ids = rng.sample(range(100000, 999999), 2 * copies)
    rows = []
    for a, b in zip(ids[::2], ids[1::2]):
        rows.extend([(a, 1, *RUNS[0][1:]), (b, 1, *RUNS[1][1:]), (a, 1, *RUNS[0][1:])])
    return rows


def sample(rows, cuts):
    data = [CAVE, " ".join(map(str, cuts))]
    board = levels()[11][2]
    records, slots = [], {}
    for campaign, attempt, x, y in rows:
        data.append(f"{campaign} {attempt} {x} {y}")
        b, turns = trace(board, decode(x, y))
        assert b.status == 1
        key = campaign, attempt
        score = -b.delivered, b.time, -b.energy()
        i, stored, first, second = slots.setdefault(key, (len(slots)+1, score, x, y))
        assert (x, y, score) == (first, second, stored)
        records.append(f"slot {campaign} {attempt} {i} {turns[-1]}")
    order = sorted(s for _, s, _, _ in slots.values())
    for slot, key, _, _ in sorted(slots.values(), key=lambda row: row[1]):
        d, t, e = key
        records.append(f"rank {order.index(key)+1} {slot} Q {-d} {t} {-e}")
    return ("\n".join(data) + "\n").encode(), ("\n".join(records) + "\n").encode() * len(cuts)


def prepare(root, here):
    for path in here.glob("*.vva"):
        shutil.copy(path, root)
    path = root / "main.vva"
    shutil.copy(here / "fixtures/work.vva", path)
    return path


def observe(root, compiler, ir, timeout):
    binary = root / "replay"
    subprocess.run([compiler, "build", ir, "-o", binary, "--grant", "input", "--grant", "out",
                    "--grant", "threads=2"], timeout=timeout, check=True)
    data, expected = sample(attempts(10), [15] * 128)
    (root / "in").write_bytes(data)
    with (root / "in").open("rb") as inp, (root / "out").open("wb") as out:
        with subprocess.Popen([binary], stdin=inp, stdout=out) as child:
            try:
                tasks = Path(f"/proc/{child.pid}/task")
                seen = []
                deadline = time.monotonic() + min(timeout, 30)
                while child.poll() is None and time.monotonic() < deadline:
                    try:
                        seen = [t.name for t in tasks.iterdir()]
                    except FileNotFoundError:
                        break
                    if len(seen) > 1:
                        break
                    time.sleep(0.0002)
                assert child.wait(timeout=timeout) == 0
            finally:
                if child.poll() is None:
                    child.kill()
    assert (root / "out").read_bytes() == expected
    print("bounded native replay", child.pid, "tasks", seen)
    assert len(seen) > 1


def split_replay(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        source = prepare(root, here)
        ir = emit(root)
        rows = attempts(2)
        rows.append((rows[0][0], 2, "05226", "00000"))
        data, expected = sample(rows, [0, 1, 4, 7])
        for width in (1, 2):
            result = subprocess.run([compiler, "run", ir, "--engine", engine, "--grant", "input",
                                     "--grant", "out", "--grant", f"threads={width}"],
                                    input=data, capture_output=True, timeout=timeout, check=True)
            compare(result.stdout.splitlines(), expected.splitlines())
        source.write_text(source.read_text().replace("cut, right)", "cut, left)"))
        refuse(compiler, source, timeout, "E_BORROW", "conflicts with exclusive borrow")
        if engine == "native":
            observe(root, compiler, ir, timeout)
        print("7 attempts, four cuts, widths 1 and 2, verified every slot and league rank")
