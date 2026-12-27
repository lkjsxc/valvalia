"""Link directly against Span Grep. Keep both older pins in the inherited cases."""
import shutil
import subprocess
from check import HERE, emit, invoke
from probes import FIXTURES, refuse

PIN = "5f74bb467d58dc67ff8830954b8a50287a64a848"
PEER = "examples/programs/spangrep"
ITEMS = [(7, 5, 7), (1, 0, 2), (2, 0, 0), (3, 1, 4), (4, 2, 2), (5, 2, 4),
         (6, 3, 5), (8, 7, 7), (9, 7, 7), (10, 9, 8)]


def stage(root, entry, *modules):
    directory = root / entry
    directory.mkdir()
    archive = subprocess.check_output(["git", "archive", PIN, PEER, "LICENSE", "NOTICE"], timeout=20)
    subprocess.run(["tar", "-xC", directory], input=archive, check=True, timeout=20)
    shutil.copy(directory/PEER/"selection.vva", directory)
    for name in ("selection.vva", "LICENSE", "NOTICE"):
        peer = f"{PEER}/{name}" if name.endswith(".vva") else name
        assert (directory/name).read_bytes() == subprocess.check_output(
            ["git", "show", f"{PIN}:{peer}"], timeout=20)
    shutil.copy(HERE/"ordered.vva", directory)
    for module in ("proposals", *modules):
        shutil.copy(FIXTURES/(module+".vva"), directory)
    shutil.copy(FIXTURES/(entry+".vva"), directory/"main.vva")
    return directory


def decide(items):
    occupied = set()
    winners, skipped = [], []
    for item in sorted(items, key=lambda p: p[1]):
        _, a, b = item
        claim = set(range(a, b)) or {a}
        if b < a or occupied & claim:
            skipped.append(item)
        else:
            winners.append(item)
            occupied.update(claim)
    return winners, skipped


def selection(suite, tree):
    root = stage(suite.root, "joined")
    actual = invoke("run", emit(root), "--engine", suite.engine, "--grant", "out")
    expected = [f"{tag} {i} {a} {b}" for items in (ITEMS, [(i, a, a) for i, a, _ in ITEMS])
                for tag, group in zip("WS", decide(items)) for i, a, b in group]
    assert actual.splitlines() == expected, actual
    print("checked", len(expected), "ordered decisions from", PIN)


def pages(suite, tree):
    root = stage(suite.root, "paged", "pages")
    invoke("run", emit(root), "--engine", suite.engine)
    path = root/"pages.vva"
    path.write_text(path.read_text().replace("Span = Range", "Span = Other") + """
pub struct Other {}
impl Bounds for Other {
    fn begin(&self) -> usize { 0 }
    fn end(&self) -> usize { 0 }
}
""")
    refuse(root/"main.vva", "pages.vva:4:33: E_TRAIT", "associated-type equality binding does not match")


def parallel(suite, tree):
    import time
    from pathlib import Path
    root = stage(suite.root, "parallel")
    expected = b""
    for text in (b"001abcdef", b"002ghijkl", b"003mnopqr"):
        for i, start, end in reversed(decide(ITEMS)[0]):
            text = text[:start] + bytes([65+i]) + text[end:]
        expected += text + b"\n"
    expected *= 4
    for width in (1, 2):
        grants = ["--grant", "input", "--grant", "out", "--grant", f"threads={width}"]
        answer = invoke("run", root/"main.vva", "--engine", suite.engine, *grants, data=b"x")
        assert answer.encode() == expected, answer
        print(suite.engine, width, "checked 12 document results")
    if suite.engine == "native":
        binary = root/"threads"
        invoke("build", root/"main.vva", "-o", binary, *grants)
        (root/"batch").write_bytes(b"x"*96)
        peak = 0
        with (root/"batch").open("rb") as data, (root/"out").open("wb") as out:
            with subprocess.Popen([binary], stdin=data, stdout=out) as child:
                try:
                    deadline = time.monotonic()+30
                    while child.poll() is None:
                        if time.monotonic() > deadline:
                            raise TimeoutError("thread sample")
                        try:
                            peak = max(peak, len(list(Path(f"/proc/{child.pid}/task").iterdir())))
                        except FileNotFoundError:
                            pass
                        time.sleep(.0001)
                finally:
                    if child.poll() is None:
                        child.kill()
                    child.wait()
        assert child.returncode == 0 and (root/"out").read_bytes() == expected*96
        print("native simultaneous tasks", peak)
        assert peak >= 2
    path = root/"main.vva"
    path.write_text(path.read_text().replace("resolve(store, cut, right)", "resolve(store, cut, left)"))
    refuse(path, "E_BORROW", "exclusive borrow")
