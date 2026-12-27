"""Independent clean builder and observable history checks for Build Mill."""

import argparse
import time
import socket
import select
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]
TIMEOUT = int(os.environ.get("VALVALIA_MILL_TEST_SECONDS", "90"))
DEMO = (HERE / "fixtures/demo").read_text()
DIAMOND = DEMO + "extra spare copy - unused\n"


# Only inside a fresh suite. Each emitted IR and child path is immutable
# for the life of that suite. The executable reopens grants on every run.
executables = {}


def command(*args, data=b""):
    argv = [COMPILER, *args]
    if args[0] == "run" and args[2:4] == ("--engine", "native"):
        if args not in executables:
            elf = args[1].parent / f"program{len(executables)}"
            command("build", args[1], "-o", elf, *args[4:])
            executables[args] = elf
        argv = [executables[args]]
    result = subprocess.run(argv, input=data, capture_output=True, timeout=TIMEOUT)
    if result.returncode or result.stderr:
        raise RuntimeError((args, result.returncode, result.stderr.decode(), result.stdout[:200]))
    return result.stdout


def emit(source, root):
    ir = root / (source.stem + ".vvair")
    command("ir", source, "--no-store", "-o", ir)
    return ir


def snapshot(root):
    return {str(p.relative_to(root)): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")}


def expand(path, files):
    data = bytearray()
    for line in files[path].splitlines(keepends=True):
        if line.startswith(b"!include "):
            data.extend(expand(line[9:].rstrip(b"\r\n").decode(), files))
        else:
            data.extend(line)
    return bytes(data)


def clean(manifest, files):
    header, *rows = manifest.splitlines()
    goal = header.split()[1]
    targets = {}
    for row in rows:
        name, output, recipe, option, *inputs = row.split()
        targets[name] = (output, recipe.removesuffix(".once"), option, inputs)
    needed = set()

    def visit(name):
        if name not in needed:
            needed.add(name)
            for item in targets[name][3]:
                if item.startswith("@"):
                    visit(item[1:])

    for name in targets if goal == "*" else goal.split(","):
        visit(name)
    outputs, results = {}, {}
    while needed:
        ready = [name for name in needed if all(
            not item.startswith("@") or item[1:] in results for item in targets[name][3])]
        name = min(ready)
        needed.remove(name)
        file, kind, option, inputs = targets[name]
        if "|" in inputs:
            inputs = inputs[:inputs.index("|")]
        parts = [results[x[1:]] if x.startswith("@") else files[x] for x in inputs]
        if kind == "archive":
            data = b"".join(len(x).to_bytes(2, "little") + x for x in parts)
        elif kind == "expand":
            data = expand(inputs[0], files)
        elif kind == "join":
            data = (b"" if option == "-" else bytes.fromhex(option)).join(parts)
        else:
            assert kind == "copy" and len(parts) == 1
            data = parts[0]
        results[name] = outputs[file] = data
    return list(results), outputs


class Suite:
    def __init__(self, root, engine, completed):
        self.root = root
        self.engine = engine
        self._program = None
        self.extra = []
        self.completed = completed
        self.src = root / "src"
        self.work = root / "work"
        shutil.copytree(HERE / "fixtures/src", self.src)
        self.reset()

    @property
    def program(self):
        if self._program is None:
            self._program = emit(HERE / "main.vva", self.root)
        return self._program

    @program.setter
    def program(self, value):
        self._program = value

    def record(self, case):
        if case in self.completed:
            raise AssertionError(f"duplicate {case}")
        self.completed.add(case)

    def group(self, name):
        self.section = name
        self.ordinal = 0

    def passed(self, count=1):
        for _ in range(count):
            self.ordinal += 1
            self.record(f"{self.section}.{self.ordinal}")

    def reset(self):
        if self.work.exists():
            shutil.rmtree(self.work)
        self.work.mkdir()
        (self.work / "writer").touch()

    def put(self, path, data):
        dest = self.src / path
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(data)

    def run(self, manifest, *, error=None, reasons=None, publish=True):
        files = snapshot(self.src)
        before = snapshot(self.work)
        current = int.from_bytes(before.get("current", b""), "little")
        actual = command("run", self.program, "--engine", self.engine,
                         "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                         "--grant", "input", "--grant", "out", *self.extra, data=manifest.encode()).decode()
        assert snapshot(self.src) == files
        after = snapshot(self.work)
        if current:
            prefix = f"files{current}/"
            for key in before:
                if key.startswith(prefix):
                    assert before[key] == after[key], key
        if error:
            assert actual == f"error {error}\n", (actual, error)
            assert before == after
        else:
            dry = manifest.startswith("dry ")
            order, expected = clean(manifest, files)
            if dry or not publish:
                assert after == before
                generation = current
            else:
                generation = current + 1
                while any(f"{prefix}{generation}" in before for prefix in ("files", "cache", "sealed")):
                    generation += 1
            if not dry:
                selected = int.from_bytes(after["current"], "little")
                observed = snapshot(self.work / f"files{selected}")
            else:
                observed = expected
            log = []
            for name in order:
                reason = (reasons or {}).get(name, "cold")
                action = "hit" if reason == "exact" else ("plan" if dry else "run")
                log.append(f"{action} {name} {reason}")
            log.append(f"generation {generation}")
            assert (actual.splitlines(), observed) == (log, expected), (
                actual.splitlines(), observed, log, expected)
            if not dry:
                assert after["current"] == generation.to_bytes(1 if generation < 256 else 2, "little")
        self.passed()
        return actual

    def bundles(self):
        self.run(DIAMOND.replace("build", "dry"))
        self.run(DIAMOND)
        self.put("unused", b"\x00\xff")
        self.run(DIAMOND.replace("bundle\n", "*\n", 1), reasons=self.warm_diamond())
        self.run("build *\nx x copy - @x\n", error="cycle 0")
        self.run("build *\na a copy - @b\nb b copy - @a\n", error="cycle 0")
        self.run("build *\na a copy - @missing\n", error="unknown 1")
        self.run("build *\na a copy - heading\na b copy - detail\n", error="duplicate 2")
        self.run("build *\na a copy - heading\nb a copy - detail\n", error="collision 2")
        self.run("build *\nx x copy - ../escape\n", error="path 1")
        self.run("build missing\nx x copy - detail\n", error="goal 0")
        self.run("build *\nx x join fz detail\n", error="separator 1")
        self.run("build *\nx x copy - missing\n", error="open 1")
        self.put("big", b"a" * 2049)
        self.run("build *\nx x copy - big\n", error="source-size 1")
        self.put("big", b"a" * 2048)
        self.run("build *\nx x copy - /big\n", error="path 1")
        self.run("build *\nx x join - " + "big " * 9 + "\n", error="output-size 1")
        self.reset()
        self.put("dir/a", b"")
        self.run("build *\nx x archive - dir/a unused dir/a\n")

    def warm_diamond(self):
        return dict(title="exact", topic="exact", welcome="exact", bundle="exact", extra="absent")

    def active(self, prefix):
        id = int.from_bytes((self.work / "current").read_bytes(), "little")
        return self.work / f"{prefix}{id}"

    def history(self):
        self.reset()
        self.run(DEMO)
        hits = dict.fromkeys(clean(DEMO, snapshot(self.src))[0], "exact")
        self.run(DEMO, reasons=hits, publish=False)
        src = self.src / "detail"
        stat = src.stat()
        self.put("detail", b"X" + src.read_bytes()[1:])
        os.utime(src, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        assert src.stat().st_mtime_ns == stat.st_mtime_ns and src.stat().st_size == stat.st_size
        edited = dict(hits, topic="inputs", bundle="inputs")
        self.run(DEMO.replace("build", "dry"), reasons=edited)
        self.run(DEMO, reasons=edited)
        options = DEMO.replace("join 20", "join 2c")
        self.run(options, reasons=dict(hits, welcome="options", bundle="inputs"))
        src.unlink()
        self.run(options, error="open 2")
        self.put("detail", b"Xhoose a topic.\n")
        (self.active("files") / "title.txt").write_bytes(b"stale")
        self.run(options, reasons=dict(hits, title="artifact"))
        record = self.active("cache") / "topic"
        record.write_bytes(record.read_bytes()[:-1])
        self.run(options, reasons=dict(hits, topic="damaged"))
        record = self.active("cache") / "title"
        record.write_bytes(b"MILL00" + record.read_bytes()[6:])
        self.run(options, reasons=dict(hits, title="damaged"))
        (self.active("files") / "topic.txt").unlink()
        self.run(options, reasons=dict(hits, topic="artifact"))
        self.run(options.replace("build bundle", "build title"), reasons=hits)
        self.run(options.replace("title.txt", "other").replace("build bundle", "build title"),
                 reasons=dict(title="output"))

    def fragments(self):
        self.reset()
        manifest = (HERE / "fixtures/includes").read_text()
        hits = dict(page="exact", greeting="exact", help="exact")
        changed = dict(hits, page="dependencies", help="inputs")
        self.run(manifest)
        self.put("detail", b"new text\n")
        self.run(manifest, reasons=changed)
        self.put("nested/same", b"new text\n")
        self.put("section", b"!include nested/same\r\n")
        self.run(manifest, reasons=dict(hits, page="dependencies"))
        (self.src / "detail").unlink()
        self.run(manifest, reasons=hits, publish=False)
        self.put("nested/same", b"more")
        self.run(manifest, reasons=changed)
        self.put("nested/same", b"!include page")
        self.run(manifest, error="include-cycle 2")
        self.put("nested/same", b"!include ../escape\n")
        self.run(manifest, error="include-path 2")
        self.put("nested/same", b"!include absent\n")
        self.run(manifest, error="open 2")
        self.put("nested/same", b"more")
        self.run(manifest, reasons=hits, publish=False)
        incremental = snapshot(self.active("files"))
        self.reset()
        self.run(manifest)
        assert incremental == snapshot(self.active("files"))
        self.put("section", b"!include big\n" * 9)
        self.put("big", b"a" * 2048)
        self.run(manifest, error="expansion-size 2")
        self.put("section", b"!include empty-group\n" * 17)
        self.put("empty-group", b"!include zero\n" * 16)
        self.put("zero", b"")
        self.run(manifest, error="include-count 2")
        self.put("section", b"!include f0\n")
        for i in range(15):
            self.put(f"f{i}", f"!include f{i+1}\n".encode())
        self.run(manifest, error="include-depth 2")
        self.put("section", b"x!include absent\n!include zero\nending")
        self.run(manifest, reasons=changed)
        self.run("build *\nx x expand - @x\n", error="fragment 1")

    def order_witness(self):
        self.reset()
        self.put("a", b"A")
        self.put("b", b"B")
        original = "build *\nx out join 2c a b\n"
        reversed_order = original.replace("a b", "b a")
        self.run(reversed_order)
        self.reset()
        self.run(original)
        self.run(reversed_order, reasons={"x": "inputs"})

    def integrity(self):
        self.reset()
        self.put("letter", b"A")
        one = "build *\nx out copy - letter\n"
        self.run(one)
        record = self.active("cache") / "x"
        raw = record.read_bytes()
        assert int.from_bytes(raw[-4:], "little") == zlib.adler32(raw[:-4])
        # Change the key alone to agree with the next source snapshot. The
        # stale result and the selected artifact still agree with each other.
        assert raw.count(b"A") >= 2
        record.write_bytes(raw.replace(b"A", b"B", 1))
        self.put("letter", b"B")
        self.run(one, reasons={"x": "damaged"})
        self.run(one.replace("copy", "archive"), reasons={"x": "recipe"})
        self.run("build *\nx out join - letter letter\n", reasons={"x": "recipe"})
        self.put("other", b"B")
        self.run("build *\nx out join - letter other\n", reasons={"x": "inputs"})
        record = self.active("cache") / "x"
        record.write_bytes(bytes(131073))
        self.run("build *\nx out join - letter other\n", reasons={"x": "absent"})

    def bounds(self):
        self.put("letter", b"B")
        self.reset()
        targets = "".join(f"t{i} o{i} copy - letter\n" for i in range(32))
        self.run("build *\n" + targets)
        self.run("build *\n" + targets + "t32 o32 copy - letter\n",
                 reasons={**{f"t{i}": "exact" for i in range(32)}, "t32": "absent"})
        for i in range(65):
            self.put(f"item{i}", bytes([i]))
        all_files = " ".join(f"item{i}" for i in range(64))
        many = f"build *\na all join - {all_files}\n"
        self.run(many, reasons={"a": "absent"})
        self.run(many + "b one copy - item64\n", error="source-count 2")
        self.run(many.rstrip() + " item64\n", error="arity 1")
        self.run("build *\nx out copy - a//b\n", error="path 1")
        self.run("build *\nx out copy - ./b\n", error="path 1")
        self.run("build *\nx out copy - letter\n" + " " * 65536, error="manifest-size 0")
        self.run("build *\nx out copy - letter\n", reasons={"x": "absent"})
        self.run("build *\nx out copy - letter\n", publish=False, reasons={"x": "exact"})

        for i in range(32):
            self.put(f"volume{i}", bytes([i]) * 2048)
        volumes = "build *\n"
        for i in range(4):
            group = " ".join(f"volume{8 * i + j}" for j in range(8))
            volumes += f"v{i} part{i} join - {group}\n"
        self.run(volumes, reasons={f"v{i}": "absent" for i in range(4)})
        self.run(volumes + "z excess copy - letter\n", error="source-total 5")

    def explanations(self):
        self.reset()
        text = ("build *\na one expand - doc\nb two copy - @a\nc three copy - extra\n"
                "top final join 2c @c @b\n")
        self.put("doc", b"!include mid\n")
        self.put("mid", b"!include leaf\n!include sibling\n")
        self.put("leaf", b"A")
        self.put("sibling", b"B")
        self.put("extra", b"C")
        self.run(text)

        def why(manifest, want):
            before = snapshot(self.work)
            actual = command("run", self.program, "--engine", self.engine,
                             "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                             "--grant", "input", "--grant", "out",
                             data=manifest.replace("build", "why", 1).encode())
            assert actual.decode() == want, (actual, want)
            assert snapshot(self.work) == before
            self.passed()

        self.put("leaf", b"D")
        self.put("sibling", b"E")
        path = "a -> doc -> mid -> leaf"
        prefix = f"plan a dependencies\npath {path}\nplan b inputs\npath b -> {path}\n"
        why(text, prefix + f"hit c exact\nplan top inputs\npath top -> b -> {path}\ngeneration 1\n")
        self.put("extra", b"F")
        why(text, prefix + "plan c inputs\npath c -> extra\nplan top inputs\n"
                           "path top -> c -> extra\ngeneration 1\n")
        self.run(text, reasons=dict(a="dependencies", b="inputs", c="inputs", top="inputs"))
        warm = snapshot(self.active("files"))
        hits = "hit a exact\nhit b exact\nhit c exact\n"
        why(text, hits + "hit top exact\ngeneration 2\n")
        why(text.replace("@c @b", "@b @c"), hits +
            "plan top inputs\npath top -> @b\ngeneration 2\n")
        why(text.replace("@c @b", "@c"), hits +
            "plan top inputs\npath top -> removed[1]\ngeneration 2\n")
        self.reset()
        self.run(text)
        assert snapshot(self.active("files")) == warm
        self.reset()

    def watch(self):
        self.reset()
        text = "build *\nx out expand - root\n"
        self.put("build.mill", text.encode())
        self.put("root", b"!include watched\n")
        self.put("watched", b"old")
        program = emit(HERE / "watch.vva", self.root)
        argv = [COMPILER, "run", program, "--engine", self.engine,
                "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                "--grant", "input", "--grant", "out"]
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as service:
            try:
                def tick(expected):
                    service.stdin.write(b"\n")
                    answer = b""
                    for _ in range(len(expected.splitlines())):
                        assert select.select([service.stdout], [], [], TIMEOUT)[0]
                        answer += service.stdout.readline()
                    assert answer == expected, answer
                    if not expected.startswith(b"error"):
                        assert snapshot(self.active("files")) == clean(text, snapshot(self.src))[1]
                    self.passed()

                tick(b"run x cold\ngeneration 1\n")
                original = self.src / "watched"
                stat = original.stat()
                self.put("replacement", b"new")
                replacement = self.src / "replacement"
                os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                replacement.replace(original)
                assert original.stat().st_mtime_ns == stat.st_mtime_ns
                assert original.stat().st_size == stat.st_size and original.stat().st_ino != stat.st_ino
                tick(b"run x dependencies\ngeneration 2\n")
                before = snapshot(self.work)
                original.unlink()
                tick(b"error open 1\n")
                assert snapshot(self.work) == before
                self.put("watched", b"new")
                tick(b"hit x exact\ngeneration 2\n")
                text = text.replace("expand - root", "copy - watched")
                self.put("build.mill", text.encode())
                tick(b"run x recipe\ngeneration 3\n")
                for _ in range(3):
                    tick(b"hit x exact\ngeneration 3\n")
                assert service.wait(timeout=TIMEOUT) == 0
                assert service.stdout.read() == b""
                self.passed()
            finally:
                if service.poll() is None:
                    service.kill()
                    service.wait(timeout=TIMEOUT)
        self.reset()

    def archive(self):
        import peer
        self.reset()
        archive = self.root / "runs"
        archive.mkdir(mode=0o700)
        files = {"prefix": b"\x00\xff", "old": b"B", "new": b"C", "empty": b""}
        for key, value in files.items():
            self.put(key, value)
        batch = (HERE / "fixtures/archive").read_text()
        expected = [clean(text, files)[1] for text in batch.split("%%\n")[:2]] + [{}]
        entry = emit(HERE / "archive.vva", self.root)
        log = command("run", entry, "--engine", self.engine,
                      "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                      "--grant", f"archive={archive}", "--grant", "input", "--grant", "out",
                      data=batch.encode())
        assert log.endswith(b"generation 2\nerror open 1\ncatalog 3\n"), log
        assert (self.work / "current").read_bytes() == b"\x02"
        self.passed()
        for i, artifacts in enumerate(expected, 1):
            assert snapshot(archive / f"r{i}") == artifacts
            if i < 3:
                assert snapshot(self.work / f"files{i}") == artifacts
        self.passed()
        peer.verify(self.root, self.engine, archive, expected, emit)
        self.passed(8)
        self.reset()

    def retention(self):
        self.reset()
        one = "build *\nx out copy - item\n"
        self.put("item", b"A")
        self.run(one)
        reader = emit(HERE / "pin.vva", self.root)
        argv = [COMPILER, "run", reader, "--engine", self.engine,
                "--grant", f"work={self.work}", "--grant", "input", "--grant", "out"]
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as pin:
            try:
                assert select.select([pin.stdout], [], [], TIMEOUT)[0]
                assert pin.stdout.readline() == b"generation 1\n"
                self.passed()
                # A partially staged reservation must count but never be deleted.
                interrupted = self.work / "files2"
                interrupted.mkdir()
                (interrupted / "partial").write_bytes(b"untouched")
                for i in range(3, 10):
                    self.put("item", bytes([i]))
                    self.run(one, reasons={"x": "inputs"})
                assert (self.work / "files1/out").read_bytes() == b"A"
                assert not (self.work / "files3").exists()
                assert (interrupted / "partial").read_bytes() == b"untouched"
                pin.kill()  # stale reader, no orderly release
                pin.wait(timeout=TIMEOUT)
            finally:
                if pin.poll() is None:
                    pin.kill()
                    pin.wait(timeout=TIMEOUT)
        self.put("item", b"released")
        self.run(one, reasons={"x": "inputs"})
        assert not (self.work / "files1").exists()
        assert (interrupted / "partial").read_bytes() == b"untouched"
        # In a private copy, take the normal writer lock just before reading
        # stdin, and pass it into execute. This gives us a deterministic
        # rendezvous after acquisition and before the first cache read.
        race = self.root / "race"
        race.mkdir()
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, race / source.name)
        main = race / "main.vva"
        driver = main.read_text().replace("    let batch =", """
    let writer = publication::lock(&mut work).unwrap();
    out.write(b"held\\n");
    let batch =""").replace("for text in batch {", "if let Some(text) = batch.first() {")
        main.write_text(driver.replace("text.as_str(), &mut engine", "text.as_str(), &mut engine, writer"))
        build = race / "build.vva"
        source = build.read_text().replace("text: &str, engine: &mut E)", "text: &str, engine: &mut E, writer: File)")
        source = source.replace("engine, snapshot())", "engine, snapshot(), writer)").replace(
            "loaded: Snapshot)", "loaded: Snapshot, writer: File)")
        build.write_text(source.replace("    let writer = crate::publication::lock(work)?;", ""))
        program = emit(main, race)
        argv = [COMPILER, "run", program, "--engine", self.engine, "--grant", f"src={self.src}",
                "--grant", f"work={self.work}", "--grant", "input", "--grant", "out"]
        self.put("item", b"after")
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as contender:
            try:
                assert select.select([contender.stdout], [], [], TIMEOUT)[0]
                assert contender.stdout.readline() == b"held\n"
                self.run(one, error="busy 0")
                out, _ = contender.communicate(one.encode(), timeout=TIMEOUT)
                assert contender.returncode == 0 and out == b"run x inputs\ngeneration 11\n", out
                assert snapshot(self.active("files")) == clean(one, snapshot(self.src))[1]
                self.passed()
            finally:
                if contender.poll() is None:
                    contender.kill()
                    contender.wait(timeout=TIMEOUT)
        self.reset()
        for i in range(1, 9):
            (self.work / f"files{i}").mkdir()
        self.run(one, error="quota 0")
        (self.work / "unknown").touch()
        self.run(one, error="ownership 0")
        self.reset()
        self.run(one)

    def generations(self):
        self.reset()
        text = "build *\na result copy - data\n"
        changed = {"a": "inputs"}
        self.put("data", b"A")
        self.run(text)
        old = self.active("files") / "result"
        with old.open("rb") as reader:
            for value in [b"B", b"C"]:
                self.put("data", value)
                self.run(text, reasons=changed)
            assert reader.read() == old.read_bytes() == b"A"
        assert (self.work / "files2/result").read_bytes() == b"B"
        scratch = self.root / "crash"
        scratch.mkdir()
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, scratch / source.name)
        publication = scratch / "publication.vva"
        original = publication.read_text()
        correct = self.program
        self.put("data", b"D")
        for point, selector in [("before", 3), ("after", 5)]:
            anchor = ('    work.rename("pending", "current")' if point == "before" else
                      '    work.sync().map_err(|_| fault("commit-sync"')
            assert original.count(anchor) == 1
            publication.write_text(original.replace(anchor,
                '    if next > 0 { return Err(fault("injected", 0)); }\n' + anchor))
            dest = scratch / point
            dest.mkdir()
            self.program = emit(scratch / "main.vva", dest)
            result = command("run", self.program, "--engine", self.engine,
                             "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                             "--grant", "input", "--grant", "out", data=text.encode())
            assert result == b"error injected 0\n"
            assert (self.work / "current").read_bytes() == bytes([selector])
            assert (self.active("files") / "result").read_bytes() == (b"C" if point == "before" else b"D")
            assert old.read_bytes() == b"A"
            self.passed()
            self.program = correct
            if point == "before":
                self.put("data", b"C")
            self.run(text, publish=False, reasons={"a": "exact"})
            self.put("data", b"D")
        self.reset()
        (self.work / "current").write_bytes(bytes([254]))
        self.run(text, error="unsealed 0")
        (self.work / "sealed254").write_bytes(bytes([254]))
        self.run(text, reasons={"a": "absent"})
        self.put("data", b"E")
        self.run(text, reasons=changed)
        assert (self.work / "current").read_bytes() == b"\x00\x01"

    def audit(self):
        self.reset()
        text = "build *\na one join 2c left right\nb two copy - @a\n"
        self.put("left", b"x")
        self.put("right", b"x")
        self.run(text)
        swapped = text.replace("left right", "right left")
        def explain(target):
            before = snapshot(self.work)
            result = command("run", self.program, "--engine", self.engine, "--grant", f"src={self.src}",
                             "--grant", f"work={self.work}", "--grant", "input", "--grant", "out",
                             data=swapped.replace("build", "audit", 1).encode())
            assert result == b"plan a inputs\npath a -> right\n" + target + b"generation 1\n", result
            assert snapshot(self.work) == before
            self.passed()

        explain(b"hit b exact\nreuse b via @a equal-bytes after a -> right\n")
        self.put("right", b"y")
        explain(b"plan b inputs\npath b -> a -> right\n")
        self.put("right", b"x")
        self.run(swapped, reasons=dict(a="inputs", b="exact"))
        self.reset()

    def checkpoint(self):
        self.reset()
        program = emit(HERE / "discover.vva", self.root)
        self.put(".epoch", b"2")
        self.put("root", b"".join(f"!include f{i}\n".encode() for i in range(31)))
        for i in range(31):
            self.put(f"f{i}", bytes([i]))
        def discover(want):
            actual = command("run", program, "--engine", self.engine, "--grant", f"src={self.src}",
                             "--grant", f"work={self.work}", "--grant", "out")
            assert actual == want, actual
            self.passed()

        discover(b"partial 2 0 8\n")
        assert not (self.work / "result").exists()
        self.put(".epoch", b"3")
        self.put("f0", b"z")
        self.put(".epoch", b"4")
        discover(b"partial 4 0 8\n")
        discover(b"partial 4 8 16\n")
        discover(b"partial 4 16 24\n")
        discover(b"complete 4 24 32\n")
        expected = expand("root", snapshot(self.src))
        assert (self.work / "result").read_bytes() == expected == b"z" + bytes(range(1, 31))
        discover(b"complete 4 32 32\n")
        index = self.work / "index"
        damaged = bytearray(index.read_bytes())
        damaged[-1] ^= 1
        index.write_bytes(damaged)
        discover(b"error index 0\n")
        assert (self.work / "result").read_bytes() == expected
        self.reset()

    def interrupted(self):
        self.rolling(True)

    def rolling(self, interrupt=False):
        import peer
        import json
        self.reset()
        folder = self.root / ("interrupted" if interrupt else "rolling")
        folder.mkdir()
        archive = folder / "runs"
        archive.mkdir()
        routes, code = peer.load(folder)
        server = emit(code / "main.vva", code)
        entry = emit(HERE / "rolling.vva", folder)
        pin = emit(HERE / "pin.vva", folder)
        text = "build *\na first copy - leaf\nb second archive - @a leaf\n"
        self.put("leaf", b"\0A")
        def offer(request, expected):
            log = command("run", entry, "--engine", self.engine, "--grant", f"src={self.src}",
                          "--grant", f"work={self.work}", "--grant", f"archive={archive}",
                          "--grant", "input", "--grant", "out", data=request.encode())
            assert log == expected, log
            self.passed()

        def selected():
            id = (archive / "latest").read_bytes()
            assert id in (b"\x01", b"\x02")
            return archive / f"snapshot{id[0]}"

        def verify(port, id, expected):
            def get(path, status=200):
                with routes.connect(port) as sock, sock.makefile("rb") as stream:
                    sock.sendall(routes.request(path, "GET", True))
                    line, _, data = routes.response(stream)
                    assert int(line.split()[1]) == status, (line, path)
                    return data
            latest = json.loads(get("/runs/latest"))
            assert latest["id"] == f"r{id}"
            actual = {item["name"]: get(f"/runs/r{id}/artifacts/" + item["name"])
                      for item in latest["artifacts"]}
            assert actual == expected
            get(f"/runs/r{3-id}/artifacts/first", 404)
            self.passed()

        offer(text, b"offered 1\n")
        first = clean(text, snapshot(self.src))[1]
        with subprocess.Popen([COMPILER, "run", pin, "--engine", self.engine,
                               "--grant", f"work={self.work}", "--grant", "input", "--grant", "out"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
            try:
                assert select.select([reader.stdout], [], [], TIMEOUT)[0]
                assert reader.stdout.readline() == b"generation 1\n"
                with routes.server(server, self.engine, selected()) as old:
                    self.put("leaf", b"\0B")
                    if interrupt:
                        self.stop_offers(folder, archive, text)
                    offer(text, b"offered 2\n")
                    second = clean(text, snapshot(self.src))[1]
                    before = snapshot(archive)
                    offer(text, b"unchanged 2\n")
                    offer(text.replace("copy - leaf", "copy - @b"), b"error cycle 0\n")
                    assert snapshot(archive) == before
                    with routes.server(server, self.engine, selected()) as new:
                        verify(old, 1, first)
                        verify(new, 2, second)
                        assert snapshot(self.work / "files1") == first
                        assert snapshot(self.work / "files2") == second
                reader.communicate(b"\n", timeout=TIMEOUT)
                assert reader.returncode == 0
            finally:
                if reader.poll() is None:
                    reader.kill()
                    reader.wait(timeout=TIMEOUT)
        self.reset()

    def stop_offers(self, folder, archive, text):
        import fcntl
        original = snapshot(archive / "snapshot1")
        gate = archive / "gate"
        gate.touch()
        for i, anchor in enumerate(('    runs.commit(', '    archive.rename("next"')):
            dest = folder / str(i)
            dest.mkdir()
            for path in HERE.glob("*.vva"):
                shutil.copy(path, dest)
            entry = dest / "rolling.vva"
            source = entry.read_text()
            assert source.count(anchor) == 1
            entry.write_text(source.replace(anchor, """
    let mut wait = archive.open_regular("gate").unwrap();
    archive.open_append("paused").unwrap().write_all(b"!").unwrap();
    wait.lock_wait().unwrap();
""" + anchor))
            ir = emit(entry, dest)
            ready = archive / "paused"
            with gate.open("rb") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with subprocess.Popen([COMPILER, "run", ir, "--engine", self.engine,
                        "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                        "--grant", f"archive={archive}", "--grant", "input", "--grant", "out"],
                        stdin=subprocess.PIPE) as child:
                    try:
                        child.stdin.write(text.encode())
                        child.stdin.close()
                        until = time.monotonic() + TIMEOUT
                        while not ready.exists() or ready.stat().st_size == 0:
                            assert child.poll() is None and time.monotonic() < until
                            time.sleep(.02)
                        assert (archive / "latest").read_bytes() == b"\x01"
                        assert (archive / "next").exists() == bool(i)
                        assert snapshot(archive / "snapshot1") == original
                    finally:
                        child.kill()
                        child.wait(timeout=TIMEOUT)
            ready.unlink()
            self.passed()

    def streams(self):
        dst = self.root / "streams"
        dst.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, dst)
        for name in ("abstract", "stream"):
            shutil.copy(HERE / "fixtures" / (name + ".vva"), dst)
        job = dst / "abstract.vva"
        bad = subprocess.run([COMPILER, "check", job, "--no-store"], timeout=TIMEOUT, capture_output=True)
        assert bad.returncode and b":4:1: E_AUTHORITY function evaluate" in bad.stderr
        assert b"abstract callee without an authority contract" in bad.stderr
        self.passed()
        twin = dst / "promised.vva"
        twin.write_text(job.read_text().replace("trait Job { fn", "trait Job { #[authority()] fn"))
        assert command("run", emit(twin, dst), "--engine", self.engine) == b""
        self.passed()
        assert command("run", emit(dst / "stream.vva", dst), "--engine", self.engine) == b""
        self.passed()
        query = emit(HERE / "depscan.vva", dst)
        answer = command("run", query, "--engine", self.engine, "--grant", "input", "--grant", "out",
                         data=b"a: b b\\ c\n%%\nb: x\\ y\n")
        assert answer == b"2,1 3 23\tb\tb c\tx y\n", answer
        self.passed()

    def turns(self):
        import tarfile
        rows = ("build *\nb b copy - input\nd d copy - @a\nc c copy - input\n"
                "a a copy - input\ne e copy - input\n")
        program = emit(HERE / "turns.vva", self.root)
        order = clean(rows, {"input": b"x"})[0]
        slots = "bdcae"
        for masks in ([0, 23, 31, 31], [31, 31, 31, 0]):
            done, expected = set(), []
            for mask in masks:
                ready = [name for name in order if name not in done and mask & (1 << slots.index(name))
                         and (name != "d" or "a" in done)]
                done.update(ready[:2])
                expected.append(" ".join([str(len(ready[2:])), *ready[:2]]))
            data = (" ".join(map(str, masks)) + "\n" + rows).encode()
            actual = command("run", program, "--engine", self.engine, "--grant", "input",
                             "--grant", "out", data=data)
            assert actual.decode().splitlines() == expected, (actual, expected)
            self.passed()

        pin = "f96281fb9a3ae48c25cc6a41999135586e2de93e"
        peer = "examples/programs/termhub"
        dest = self.root / "session"
        dest.mkdir()
        archive = dest / "hub.tar"
        subprocess.run(["git", "archive", "-o", archive, pin, peer, "LICENSE", "NOTICE"],
                       timeout=TIMEOUT, check=True)
        with tarfile.open(archive) as bundle:
            bundle.extractall(dest, filter="data")
        folder = dest / peer
        shared = HERE / "ready.vva"
        assert not (folder / shared.name).exists()
        shutil.copy(shared, folder)
        shutil.copy(HERE / "fixtures/hub.vva", folder)
        assert (folder / shared.name).read_bytes() == shared.read_bytes()
        masks = bytes([0, 23, 31, 31, 128, 255, 254, 255])
        cursor, expected = 0, []
        for mask in masks:
            slots = sorted((i for i in range(8) if mask & (1 << i)), key=lambda i: (i-cursor) % 8)
            expected.append(" ".join(map(str, [len(slots[2:]), *slots[:2]])))
            if slots:
                cursor = (slots[:2][-1]+1) % 8
        ir = emit(folder / "hub.vva", folder)
        actual = command("run", ir, "--engine", self.engine, "--grant", "input", "--grant", "out", data=masks)
        assert actual.decode().splitlines() == expected, (actual, expected)
        self.passed()

    def retry(self):
        dest = self.root / "retry"
        dest.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, dest)
        shutil.copy(HERE / "fixtures/probe.vva", dest)
        (dest / "worker.vva").write_text(
            "mod encoding; mod error; mod frame; mod packet; mod recipe; mod probe;\n"
            "pub fn main(channel: Channel) -> i64 { probe::main(channel) }\n")
        parent = dest / "parent.vva"
        parent.write_text(parent.read_text().replace("        build::report(&mut out, result);",
            '        let (sent, completed) = engine.counts();\n'
            '        out.write(format!("{} {}\\n", sent, completed).as_bytes());\n'
            '        build::report(&mut out, result);'))
        ir = emit(parent, dest)
        key = dest / "key"
        with key.open("xb") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(os.urandom(32))
        child = dest / "child"
        command("build-child", dest / "worker.vva", "--no-store", "--image-key", key, "-o", child)
        for failed in "ab":
            for once in "ab":
                self.reset()
                rows = "build *\n"
                for name in "ab":
                    self.put(name, b"Yes" if name == failed else b"done")
                    recipe = "copy.once" if name == once else "copy"
                    rows += f"{name} {name} {recipe} - {name}\n"
                result = command("run", ir, "--engine", self.engine, "--grant", f"src={self.src}",
                                 "--grant", f"work={self.work}", "--grant", "input", "--grant", "out",
                                 "--grant", "clock", "--grant", f"image={child}", "--image-key", key,
                                 "--grant", "threads=2", data=rows.encode())
                if once == failed:
                    assert result == b"2 1\nerror early-exit 1\n", result
                    assert snapshot(self.work) == {"writer": b""}
                else:
                    assert result == b"3 2\nrun a cold\nrun b cold\ngeneration 1\n", result
                    assert snapshot(self.active("files")) == clean(rows, snapshot(self.src))[1]
                self.passed()
        self.reset()

    def walk(self):
        dest = self.root / "walk"
        dest.mkdir()
        for name in ("manifest", "dependency", "graph", "error"):
            shutil.copy(HERE / (name + ".vva"), dest)
        for name in ("walk.vva", "walk.mill"):
            shutil.copy(HERE / "fixtures" / name, dest)
        entry = emit(dest / "walk.vva", dest)
        with subprocess.Popen([COMPILER, "run", entry, "--engine", self.engine, "--grant", "input",
                               "--grant", "out"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as proc:
            try:
                for name in (b"top", b"left", b"leaf", b"right"):
                    assert select.select([proc.stdout], [], [], TIMEOUT)[0]
                    assert proc.stdout.readline() == name + b"\n"
                    proc.stdin.write(b"+")
                assert proc.communicate(timeout=TIMEOUT)[0] == b"done\n" and not proc.returncode
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=TIMEOUT)
        self.passed()
        self.reset()
        self.put("header", b"X")
        rows = (dest / "walk.mill").read_text()
        self.run(rows)
        self.run(rows.replace("copy - header", "copy - @top"), error="cycle 0")
        self.run(rows, reasons=dict.fromkeys(("top", "left", "right", "leaf"), "exact"), publish=False)
        self.reset()

    def errors(self):
        self.reset()
        for name in ("out.d", "missing header"):
            (self.src / name).unlink(missing_ok=True)
        (self.work / "writer").unlink()
        self.put("root.c", b"C")
        program = emit(HERE / "generated.vva", self.root)
        def check(want):
            actual = command(*self.generated_args(program))
            assert actual == want, (actual, want)
            if want.startswith(b"input "):
                # The planner failed before acquisition of the dispatch lock.
                assert snapshot(self.work) == {}
            self.passed()

        check(b"input open 0 out.d\n")
        malformed = b"object: root.c wrong#"
        self.put("out.d", malformed)
        check(f"input dep-syntax {len(malformed)} out.d\n".encode())
        self.put("out.d", b"object: root.c missing\\ header\n")
        check(b"input open 0 missing header\n")
        self.put("missing header", b"H" * 2049)
        check(b"input source-size 2048 missing header\n")
        self.put("missing header", b"H" * 2048)
        check(b"run stamp cold\nrun unit cold\nrun link cold\ngeneration 1\n")
        assert (self.active("files") / "bundle").read_bytes() == b"C" + b"H" * 2048
        self.reset()

    def shared(self):
        program = emit(HERE / "readiness.vva", self.root)
        def sample(edges, done, rounds=1):
            data = f"{rounds} {' '.join(done)}\nbuild *\n"
            missing, ready = [], []
            for name, deps in edges.items():
                fields = " ".join("@" + dep for dep in deps) or "source"
                data += f"{name} {name} join - {fields}\n"
                if name not in done:
                    blockers = [d for d in edges if d in deps and d not in done]
                    if blockers:
                        missing.append(" ".join([name, *blockers]))
                    else:
                        ready.append(name)
            missing.append(" ".join(["ready", *sorted(ready)]))
            return data.encode(), ("\n".join(missing) + "\n").encode()

        diamond = {"top": ["a", "b"], "b": ["leaf"], "a": ["leaf", "leaf"], "leaf": []}
        cycle = dict(diamond, leaf=["top"])
        for width in (1, 2):
            grants = ["--grant", "input", "--grant", "out", "--grant", f"threads={width}"]
            for graph, done in [(diamond, []), (diamond, ["leaf"]), (diamond, ["b", "leaf"]), (cycle, [])]:
                data, want = sample(graph, done)
                actual = command("run", program, "--engine", self.engine, *grants, data=data)
                assert actual == want, (width, actual, want)
                self.passed()
            if self.engine == "native":
                # Observe the executable itself. Compilation has already finished.
                exe = executables[("run", program, "--engine", self.engine, *grants)]
                graph = {f"n{i}": ["n0"] if i else [] for i in range(128)}
                data, want = sample(graph, ["n0"], 256)
                peak = 0
                with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
                    try:
                        tasks = Path(f"/proc/{child.pid}/task")
                        child.stdin.write(data)
                        child.stdin.close()
                        until = time.monotonic() + TIMEOUT
                        while child.poll() is None:
                            assert time.monotonic() < until
                            try:
                                peak = max(peak, len(os.listdir(tasks)))
                            except FileNotFoundError:
                                break
                            time.sleep(.0001)
                        assert child.wait(timeout=TIMEOUT) == 0 and child.stdout.read() == want
                    finally:
                        if child.poll() is None:
                            child.kill()
                            child.wait(timeout=TIMEOUT)
                print(f"native threads={width} observed peak tasks={peak}", flush=True)
                assert peak >= width
        dest = self.root / "overlap"
        dest.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, dest)
        entry = dest / "readiness.vva"
        source = entry.read_text()
        site = "scan(edges, completed, mid, right)"
        assert source.count(site) == 1
        entry.write_text(source.replace(site, "scan(edges, completed, mid, left)"))
        bad = subprocess.run([COMPILER, "check", entry, "--no-store"], timeout=TIMEOUT, capture_output=True)
        message = bad.stderr.decode()
        print(message.splitlines()[:1])
        assert bad.returncode and "E_BORROW" in message and "left" in message, message
        self.passed()

    def diagnostic(self, entry, site, reason, *grants, data=b""):
        result = subprocess.run([COMPILER, "run", entry, "--engine", self.engine, "--no-store", *grants],
                                input=data, capture_output=True, timeout=TIMEOUT)
        lines = [line for line in result.stderr.decode().splitlines() if " E_BLOCKED " not in line]
        print(lines[:1], flush=True)
        assert result.returncode and not result.stdout and len(lines) == 1, result
        assert site in lines[0] and reason in lines[0], lines

    def seal(self):
        program = emit(HERE / "turns.vva", self.root)
        graph = b"\nbuild *\na a copy - src\nb b copy - @a\n"
        for masks, want in [(b"3 3 3", b"0 a\n0 b\n0\n"),
                            (b"3 3/2 3 3", b"0 a\n0 stale\n0 a\n0 b\n"),
                            (b"3/2 3/1", b"error revision 1\n")]:
            actual = command("run", program, "--engine", self.engine, "--grant", "input",
                             "--grant", "out", data=masks + graph)
            assert actual == want, actual
            self.passed()
        dest = self.root / "relabel"
        dest.mkdir()
        entry = dest / "relabel.vva"
        worker = dest / "replies.vva"
        shutil.copy(HERE / "fixtures/relabel.vva", entry)
        shutil.copy(HERE / "permit.vva", dest)
        shutil.copy(HERE / "replies.vva", worker)
        command("run", emit(entry, dest), "--engine", self.engine)
        self.passed()
        worker.write_text(worker.read_text().replace("ticket.accept(live)",
                                                    "Dispatch { revision: live, id: 0 }.accept(live)"))
        self.diagnostic(entry, "replies.vva:4:5: E_SEAL", "declared member of permit::Dispatch in replies::complete")
        self.passed()

    def contracts(self):
        program = emit(HERE / "turns.vva", self.root)
        for masks, want in [(b"3/2 3 3", b"0 stale stale\n0 a b\n0\n"), (b"256", b"error mask 0\n")]:
            actual = command("run", program, "--engine", self.engine, "--grant", "input",
                             "--grant", "out", data=masks + b"\nbuild *\na a copy - src\nb b copy - src\n")
            assert actual == want, actual
            self.passed()

        dest = self.root / "contract"
        dest.mkdir()
        credit = dest / "credit.vva"
        shutil.copy(HERE / credit.name, credit)
        literal = dest / "literal.vva"
        count = dest / "count.vva"
        for entry in (literal, count):
            shutil.copy(HERE / "fixtures" / entry.name, entry)
        command("run", emit(literal, dest), "--engine", self.engine)
        self.passed()
        literal.write_text(literal.read_text().replace("outstanding(1, 1)", "outstanding(1, 2)"))
        self.diagnostic(literal, "literal.vva:3:21: E_CONTRACT",
                        "cannot prove precondition of `credit::outstanding`: arg1 <= arg0")
        self.passed()
        command("run", emit(count, dest), "--engine", self.engine, "--grant", "input", data=b"x")
        self.passed()
        self.diagnostic(count, "credit.vva:1: R0009", "precondition failed", "--grant", "input", data=b"xx")
        self.passed()
        credit.write_text(credit.read_text().replace("\n    issued - settled", "\n    issued"))
        self.diagnostic(count, "credit.vva:2: R0010", "postcondition failed", "--grant", "input", data=b"x")
        self.passed()

    def regenerate(self):
        self.reset()
        self.put("root.c", b"C\n")
        self.put("out.d", b"object: root.c generated.h\n")
        header = emit(HERE / "header.vva", self.root)
        generated = emit(HERE / "generated.vva", self.root)
        def generate(version):
            return command("run", header, "--engine", self.engine, "--grant", "input",
                           "--grant", f"src={self.src}", "--grant", "out", data=version)

        def rebuild(want):
            actual = command(*self.generated_args(generated))
            assert actual == want, actual

        assert generate(b"17") == b"generated.h\n"
        rebuild(b"run stamp cold\nrun unit cold\nrun link cold\ngeneration 1\n")
        old = snapshot(self.work)
        assert old["files1/bundle"] == b"C\n#define BUILD 17\n"
        self.passed()
        path = self.src / "generated.h"
        path.unlink()
        rebuild(b"input open 0 generated.h\n")
        assert snapshot(self.work) == old
        self.passed()
        assert generate(b"09") == b"error version 0\n" and not path.exists()
        self.passed()
        assert generate(b"18") == b"generated.h\n"
        rebuild(b"hit stamp exact\nrun unit inputs\nrun link inputs\ngeneration 2\n")
        assert snapshot(self.work / "files1")["bundle"] == old["files1/bundle"]
        self.passed()
        root = self.root / "make-header"
        root.mkdir()
        (root / "root.c").write_bytes(b"C\n")
        (root / "version").write_bytes(b"18")
        subprocess.run(["make", "-rR", "-j1", "-f", HERE / "fixtures/header.mk", "all"],
                       cwd=root, env={"PATH": os.defpath}, timeout=TIMEOUT, check=True, capture_output=True)
        assert path.read_bytes() == (root / path.name).read_bytes()
        outputs = {key: (root / key).read_bytes() for key in ("stamp", "object", "bundle")}
        manifest = ("build *\nstamp stamp copy - root.c\nunit object join - root.c generated.h\n"
                    "link bundle copy - @unit\n")
        assert outputs == snapshot(self.active("files")) == clean(manifest, snapshot(self.src))[1]
        self.passed()
        rebuild(b"hit stamp exact\nhit unit exact\nhit link exact\ngeneration 2\n")
        self.passed()
        self.reset()

    def interrupted_graph(self):
        import fcntl

        self.reset()
        self.put("root.c", b"C")
        for name, value in (("a.h", b"A"), ("b.h", b"B"), ("c.h", b"B")):
            self.put(name, value)

        def request(name):
            self.put("next-rule", f"object: root.c {name}\n".encode())
            (self.src / "next-rule").replace(self.src / "out.d")

        def selected(root, number, name, value):
            assert (root / "current").read_bytes() == (root / f"sealed{number}").read_bytes() == bytes([number])
            result = b"C" + value
            assert snapshot(root / f"files{number}") == dict(stamp=b"C", object=result, bundle=result)
            # Derive every expected identity, value and checksum from the request.
            def field(data):
                return len(data).to_bytes(4, "little") + data

            def record(kind, output, edges, data):
                ordered = len(edges).to_bytes(4, "little") + b"".join(field(k) + field(v) for k, v in edges)
                body = (b"MILL03" + bytes([kind]) + field(output) + field(b"") + field(ordered)
                        + field(b"") + field(data))
                return body + zlib.adler32(body).to_bytes(4, "little")

            first = (b"root.c", b"C")
            assert snapshot(root / f"cache{number}") == {
                "stamp": record(1, b"stamp", [first], b"C"),
                "unit": record(2, b"object", [first, (name, value)], result),
                "link": record(1, b"bundle", [(b"@unit", result)], result),
            }

        direct = emit(HERE / "generated.vva", self.root)
        def run(root, want):
            actual = command("run", direct, "--engine", self.engine, "--grant", f"src={self.src}",
                             "--grant", f"work={root}", "--grant", "out")
            assert actual == want, (want, actual)

        request("a.h")
        run(self.work, b"run stamp cold\nrun unit cold\nrun link cold\ngeneration 1\n")
        selected(self.work, 1, b"a.h", b"A")
        self.passed()
        dest = self.root / "graph-cut"
        dest.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, dest)
        publication = dest / "publication.vva"
        code = publication.read_text()
        anchor = "    tree.sync().map_err"
        assert code.count(anchor) == 1
        publication.write_text(code.replace(anchor, """
    let mut marker = work.open_append("writer").unwrap();
    marker.write_all(b"!").unwrap();
    let mut gate = work.open_regular("sealed1").unwrap();
    gate.lock_wait().unwrap();
""" + anchor))
        paused = emit(dest / "generated.vva", dest)
        request("b.h")
        with (self.work / "sealed1").open("rb") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with subprocess.Popen([COMPILER, *self.generated_args(paused)], stdout=subprocess.PIPE) as child:
                try:
                    deadline = time.monotonic() + TIMEOUT
                    while (self.work / "writer").read_bytes() != b"!":
                        assert child.poll() is None and time.monotonic() < deadline
                        time.sleep(.02)
                    assert (self.work / "claim2").read_bytes() == b"\x02"
                    assert (self.work / "files2/object").read_bytes() == b"CB"
                    assert b"b.h" in (self.work / "cache2/unit").read_bytes()
                    assert not (self.work / "sealed2").exists()
                    request("c.h")
                    run(self.work, b"error busy 0\n")
                    selected(self.work, 1, b"a.h", b"A")
                    self.passed()
                finally:
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=TIMEOUT)
                assert child.returncode == -9 and not child.stdout.read()
        selected(self.work, 1, b"a.h", b"A")
        self.passed()

        # One damaged claim and a separate loss model, each on a fresh copy.
        damaged = self.root / "bad-claim"
        shutil.copytree(self.work, damaged)
        (damaged / "claim2").write_bytes(b"\x01")
        run(damaged, b"error claim 2\n")
        selected(damaged, 1, b"a.h", b"A")
        self.passed()
        loss = self.root / "lost-names"
        shutil.copytree(self.work, loss)
        shutil.rmtree(loss / "files2")
        (loss / "cache2/link").unlink()
        for root in (self.work, loss):
            run(root, b"hit stamp exact\nrun unit inputs\nrun link inputs\ngeneration 2\n")
            assert not list(root.glob("claim*"))
            selected(root, 2, b"c.h", b"B")
            run(root, b"hit stamp exact\nhit unit exact\nhit link exact\ngeneration 2\n")
            selected(root, 2, b"c.h", b"B")
            self.passed()
        self.reset()

    def obligations(self):
        program = emit(HERE / "turns.vva", self.root)
        actual = command("run", program, "--engine", self.engine, "--grant", "input", "--grant", "out",
                         data=b"7 7/2 7 7\nbuild *\na a copy - src\nb b copy - src\nc c join - @a @b\n")
        assert actual == b"0 a b\n0 stale\n0 a b\n0 c\n", actual
        self.passed()
        dest = self.root / "linear"
        dest.mkdir()
        for name in ("permit.vva", "pending.vva", "replies.vva"):
            shutil.copy(HERE / name, dest)
        entry = dest / "obligation.vva"
        shutil.copy(HERE / "fixtures" / entry.name, entry)
        command("run", emit(entry, dest), "--engine", self.engine)
        self.passed()
        entry.write_text(entry.read_text().replace("return ticket.settle(live);", "return None;"))
        self.diagnostic(entry, "obligation.vva:7:20: E_OBLIGATION",
                        "cannot drop ticket: live must-consume obligation")
        self.passed()

    def generated_args(self, program):
        return ["run", program, "--engine", self.engine, "--grant", f"src={self.src}",
                "--grant", f"work={self.work}", "--grant", "out"]

    def generated(self):
        self.put("root.c", b"C")
        self.put("a.h", b"A")
        self.put("b.h", b"B")
        rule = b"object: root.c a.h\n"
        cold = b"run stamp cold\nrun unit cold\nrun link cold\ngeneration 1\n"
        def expected():
            plan = ("build *\nunit object join - " + (self.src / "out.d").read_text().split(": ")[1]
                    + "stamp stamp copy - root.c\nlink bundle copy - @unit\n")
            return clean(plan, snapshot(self.src))[1]

        for mutant in (False, True):
            dest = self.root / ("ignored" if mutant else "validated")
            dest.mkdir()
            for path in HERE.glob("*.vva"):
                shutil.copy(path, dest)
            entry = dest / "generated.vva"
            source = entry.read_text().replace("pair: bool)", "gate: &mut Stdin, log: &mut Stdout, pair: bool)")
            source = source.replace("mut out: Stdout)", "mut out: Stdout, mut input: Stdin)")
            source = source.replace("rebuild(&mut src, &mut work, ", "rebuild(&mut src, &mut work, &mut input, &mut out, ")
            entry.write_text(source.replace("loaded)", "loaded, gate, log)"))
            build = dest / "build.vva"
            body = build.read_text()
            body = body[:body.index("pub fn execute<")] + body[body.index("pub fn run_plan<"):]
            body = body.replace("loaded: Snapshot)", "loaded: Snapshot, gate: &mut Stdin, log: &mut Stdout)")
            build.write_text(body.replace("        sources.recheck(src)?;", r"""
        log.write(b"scanned\n");
        let mut ack = [0u8; 1];
        assert_eq!(gate.read(&mut ack).unwrap(), 1);
        sources.recheck(src)?;""", 1))
            if mutant:
                build = dest / "source.vva"
                guard = "live != rule.bytes"
                assert build.read_text().count(guard) == 1
                build.write_text(build.read_text().replace(guard, "false"))
            ir = emit(entry, dest)
            for edit in ("same", "rule", "source"):
                self.reset()
                self.put("out.d", rule)
                self.put("root.c", b"C")
                before = snapshot(self.work)
                with subprocess.Popen([COMPILER, *self.generated_args(ir), "--grant", "input"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as proc:
                    try:
                        assert select.select([proc.stdout], [], [], TIMEOUT)[0]
                        assert proc.stdout.readline() == b"scanned\n"
                        if edit == "source":
                            self.put("swap", b"D")
                            (self.src / "swap").replace(self.src / "root.c")
                        else:
                            self.put("swap", rule.replace(b"a.h", b"b.h") if edit == "rule" else rule)
                            (self.src / "swap").replace(self.src / "out.d")
                        log, _ = proc.communicate(b"x", timeout=TIMEOUT)
                        assert proc.returncode == 0, log
                    finally:
                        if proc.poll() is None:
                            proc.kill()
                            proc.wait(timeout=TIMEOUT)
                if edit == "same" or (edit == "rule" and mutant):
                    assert log == cold and list(self.work.glob("files*")) == [self.work / "files1"], log
                    actual = snapshot(self.active("files"))
                    wanted = expected()
                    if edit == "same":
                        assert actual == wanted
                    else:
                        assert actual == dict(stamp=b"C", object=b"CA", bundle=b"CA")
                        assert wanted == dict(stamp=b"C", object=b"CB", bundle=b"CB")
                        assert actual != wanted
                        print("ignored rule installed CA instead of CB")
                else:
                    assert log == f"error changed-{edit} 0\n".encode(), log
                    assert snapshot(self.work) == before
                    if edit == "rule":
                        direct = emit(HERE / "generated.vva", self.root)
                        assert command(*self.generated_args(direct)) == cold
                        rebuilt = snapshot(self.active("files"))
                        assert rebuilt == expected()
                        self.reset()
                        assert command(*self.generated_args(direct)) == cold
                        assert rebuilt == snapshot(self.active("files"))
                self.passed()
        self.reset()

    def make(self):
        self.reset()
        program = emit(HERE / "makefile.vva", self.root)
        def export(text):
            return command("run", program, "--engine", self.engine, "--grant", "input", "--grant", "out",
                           data=text.encode())
        text = (HERE / "fixtures/make").read_text()
        for old, new, error in [("join -", "join 2c", b"error make-recipe 1\n"),
                                ("left", "a/b", b"error make-source 2\n"),
                                ("left", "$(X)", b"error path 2\n")]:
            assert export(text.replace(old, new)) == error
            self.passed()
        root = self.root / "make"
        root.mkdir()
        file = export(text)
        assert file.startswith(b".PHONY: all\n") and b"never" not in file
        assert file.count(b"\n\tcat --") == 4
        (root / "Makefile").write_bytes(file)
        def build(*flags):
            subprocess.run(["make", "-rR", "-j1", *flags, "all"], cwd=root,
                           env={"PATH": os.defpath}, timeout=TIMEOUT, check=True, capture_output=True)
            return {p.name[2:]: p.read_bytes() for p in root.glob("O_*")}

        for name, data in {"left": b"xy", "right": b"\0\xff", "tool": b"1"}.items():
            self.put(name, data)
            (root / ("S_" + name)).write_bytes(data)
        self.run(text)
        cold = clean(text, snapshot(self.src))[1]
        assert build() == snapshot(self.active("files")) == cold
        source = root / "S_left"
        stamp = source.stat().st_mtime_ns
        self.put("left", b"xz")
        source.write_bytes(b"xz")
        os.utime(source, ns=(stamp, stamp))
        self.run(text, reasons=dict(x="inputs", y="exact", stamp="exact", pack="inputs"))
        changed = clean(text, snapshot(self.src))[1]
        assert build() == cold != changed
        assert build("-B") == snapshot(self.active("files")) == changed
        print("make -j1 matched cold closure and forced bytes, timestamp-only run kept xy")
        self.passed()
        self.reset()

    def cuts(self):
        import fcntl
        import time
        self.reset()
        self.put("data", b"old")
        text = "build *\na out copy - data\n"
        self.run(text)
        base = self.root / "full"
        shutil.copytree(self.work, base)
        for i in range(2, 9):
            for name in ("files", "cache"):
                shutil.copytree(base / f"{name}1", base / f"{name}{i}")
            (base / f"sealed{i}").write_bytes(bytes([i]))
        (base / "current").write_bytes(b"\x08")
        self.put("data", b"new")

        # Instrument after each successful file/directory sync, plus rename.
        # The test owns a second lease on the current generation as a gate.
        scratch = self.root / "cuts"
        scratch.mkdir()
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, scratch / source.name)
        main = scratch / "main.vva"
        with main.open("a") as file:
            file.write("""
fn barrier(work: &mut Directory, point: u8) {
    let mut control = work.open_regular("writer").unwrap();
    let mut which = [0u8; 1];
    if control.read(&mut which).unwrap() == 1 && which[0] == point {
        let mut marker = work.open_append("writer").unwrap();
        marker.write_all(b"!").unwrap();
        let mut wait = work.open_regular("sealed8").unwrap();
        wait.lock_wait().unwrap();
    }
}
""")
        index = 0
        for module, begin, end in [("retention", "fn retire(", "pub fn reserve("),
                                   ("publication", "pub fn publish(", None)]:
            path = scratch / (module + ".vva")
            code = path.read_text()
            if module == "publication":
                anchor = "    file.sync().map_err"
                assert code.count(anchor) == 1
                code = code.replace(anchor, '    if name == "pending" { crate::barrier(dir, 0); }\n' + anchor)
            start = code.index(begin)
            stop = code.index(end, start) if end else len(code)
            lines = []
            for line in code[start:stop].splitlines(keepends=True):
                lines.append(line)
                if "if let Some(log)" not in line and any(op in line for op in (".sync()", "write(", 'rename("pending"')):
                    index += 1
                    lines.append(f"    crate::barrier(work, {index});\n")
            path.write_text(code[:start] + "".join(lines) + code[stop:])
        assert index == 17, index
        program = emit(main, scratch)
        recovery = emit(HERE / "recover.vva", scratch)

        for point in range(index + 1):
            self.reset()
            shutil.copytree(base, self.work, dirs_exist_ok=True)
            writer = self.work / "writer"
            writer.write_bytes(bytes([point]))
            with (self.work / "sealed1").open("rb") as pin, (self.work / "sealed8").open("rb") as gate:
                for lock in (pin, gate):
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with subprocess.Popen([COMPILER, "run", program, "--engine", self.engine,
                        "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                        "--grant", "input", "--grant", "out"], stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE) as proc:
                    try:
                        proc.stdin.write(text.encode())
                        proc.stdin.close()
                        deadline = time.monotonic() + TIMEOUT
                        while writer.read_bytes() != bytes([point]) + b"!":
                            assert proc.poll() is None and time.monotonic() < deadline, point
                            time.sleep(.02)
                        if point == 3:
                            self.run(text, error="busy 0")
                    finally:
                        if proc.poll() is None:
                            proc.kill()
                        proc.wait(timeout=TIMEOUT)
                # Model a loss of all entries created since the last root
                # sync. This is separate from reopening the actual crash.
                model = self.root / f"loss{point}"
                shutil.copytree(self.work, model)
                if point == 0:
                    # The unsynced file may retain its entry but lose all data.
                    assert (model / "pending").read_bytes() == b"\x09"
                    (model / "pending").write_bytes(b"")
                if point == 1:
                    (model / "claim2").unlink()
                if point == 6:
                    (model / "claim9").unlink()
                if 8 <= point <= 12:
                    for tree in ("files9", "cache9"):
                        shutil.rmtree(model / tree)
                    (model / "sealed9").unlink(missing_ok=True)
                if point == 14:
                    (model / "pending").unlink()
                if point == 15:
                    (model / "current").write_bytes(b"\x08")
                for root, committed in [(self.work, point >= 15), (model, point >= 16)]:
                    out = command("run", recovery, "--engine", self.engine,
                                  "--grant", f"work={root}", "--grant", "out")
                    assert out.startswith(b"recovered "), (point, out)
                    assert not list(root.glob("claim*"))
                    assert not (root / "pending").exists()
                    assert (root / "files1/out").read_bytes() == b"old"
                    assert (root / "files8/out").read_bytes() == b"old"
                    assert (root / "current").read_bytes() == bytes([9 if committed else 8])
                    assert (root / "files9").exists() == committed
                    if committed:
                        assert snapshot(root / "files9") == clean(text, snapshot(self.src))[1]
                    assert (root / "files2").exists() == (point == 1 and root == model)
                    assert (root / "cache2").exists() == (point == 1 and root == model)
            self.passed()
        self.reset()

    def epochs(self):
        self.reset()
        text = "guarded *\na out expand - root\n"
        self.put("root", b"!include epoch-leaf\n")
        self.put("epoch-leaf", b"xy")
        self.put(".epoch", b"1")
        self.run(text, error="epoch 0")
        self.put(".epoch", b"2")
        self.run(text)
        # Add two stdin barriers in the private copy. Keep both production
        # validation calls, then replace files only while the child is stopped.
        dest = self.root / "epochs"
        dest.mkdir()
        for file in HERE.glob("*.vva"):
            shutil.copyfile(file, dest / file.name)
        main = dest / "main.vva"
        main.write_text(main.read_text().split("    let batch =")[0] + r"""
    let mut engine = local::Direct;
    let result = build::execute(&mut src, &mut work, "guarded *\na out expand - root\n",
                                &mut engine, &mut input, &mut out);
    build::report(&mut out, result);
}
""")
        build = dest / "build.vva"
        source = build.read_text().replace("text: &str, engine: &mut E)",
            "text: &str, engine: &mut E, pause: &mut Stdin, log: &mut Stdout)")
        source = source.replace("engine, snapshot())", "engine, snapshot(), pause, log)").replace(
            "loaded: Snapshot)", "loaded: Snapshot, pause: &mut Stdin, log: &mut Stdout)")
        gate = r'''
    log.write(b"pause\n");
    let mut ack = [0u8; 1];
    assert_eq!(pause.read(&mut ack).unwrap(), 1);
'''
        for anchor in ("    let mut sources = loaded;", "    crate::source::validate(src, epoch)?;\n    engine.finish()?;", "    engine.finish()?;"):
            assert source.count(anchor) == 1
            source = source.replace(anchor, gate + anchor)
        build.write_text(source)
        ir = emit(main, dest)
        def swap(path, data):
            self.put("swap", data)
            (self.src / "swap").replace(self.src / path)

        for point in (0, 1, 2):
            before = snapshot(self.work)
            with subprocess.Popen([COMPILER, "run", ir, "--engine", self.engine,
                    "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                    "--grant", "input", "--grant", "out"], stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, bufsize=0) as proc:
                try:
                    for step in range(point + 1):
                        assert select.select([proc.stdout], [], [], TIMEOUT)[0]
                        assert proc.stdout.readline() == b"pause\n"
                        if step == point:
                            swap(".epoch", str(5 + point*4).encode())
                            if point == 0:
                                (self.src / "epoch-leaf").unlink()
                            else:
                                swap("epoch-leaf", b"xz" if point == 1 else b"yz")
                            swap(".epoch", str(6 + point*4).encode())
                        proc.stdin.write(b"\n")
                    result, _ = proc.communicate(timeout=TIMEOUT)
                    assert proc.returncode == 0 and result == (
                        b"error open 1\n" if point == 0 else b"error mixed 0\n"), result
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=TIMEOUT)
            assert snapshot(self.work) == before
            self.passed()
            if point == 0:
                swap(".epoch", b"7")
                swap("epoch-leaf", b"xy")
                swap(".epoch", b"8")
        self.run(text, reasons={"a": "dependencies"})
        self.reset()

    def wide(self, crossing_only=False):
        self.reset()
        self.put("s", b"v")
        fan = ["base root copy - s"] + [f"t{i} o{i} join - @base @base" for i in range(66)]
        chain = ["c0 b0 copy - s"] + [f"c{i} b{i} copy - @c{i-1}" for i in range(1, 61)]
        rows = list(reversed(fan + chain))
        text = "dry *\n" + "\n".join(rows) + "\n"
        direct = self._program
        if not crossing_only:
            self.run(text + "too extra copy - s\n", error="target-limit 129")
            expected = self.run(text)
            direct = self.program
        self.program = emit(HERE / "parallel.vva", self.root)
        for width in (1, 2):
            self.extra = ["--grant", f"threads={width}"]
            if crossing_only:
                crossing = text.replace("c0 b0 copy - s", "c0 b0 copy - @base")
                crossing = crossing.replace("base root copy - s", "base root copy - @c60")
                self.run(crossing, error="cycle 0")
            else:
                assert self.run(text) == expected
                self.run(text.replace("c0 b0 copy - s", "c0 b0 copy - @c60"), error="cycle 0")
        self.extra = []
        self.program = direct
        if not crossing_only:
            self.run(text.replace("dry", "build", 1))
        self.reset()

    def crossing(self):
        self.wide(True)

    def policies(self):
        text = (HERE / "fixtures/policy").read_text()
        self.reset()
        self.put("document", b"A")
        self.put("version", b"1")
        self.run(text)
        self.put("version", b"2")
        self.run(text, reasons=dict(content="exact", end="exact", tool="inputs"))
        self.put("document", b"B")
        self.run(text, reasons=dict(content="inputs", end="inputs", tool="exact"))
        only = text.replace("end,end,tool", "end")
        self.run(only, reasons=dict.fromkeys(["content", "end", "tool"], "exact"), publish=False)
        self.run(only.replace("version", "version | @end"), error="cycle 0")
        self.run(only.replace("| @tool @tool", "|"), error="order-only 1")
        self.run(only.replace("| @tool @tool", "| version"), error="order-only 1")
        self.run(only.replace("| @tool @tool", "| @other"), error="unknown 1")
        self.run(only.replace("| @tool @tool", ""), reasons=dict(content="exact", end="exact"))
        self.reset()

    def views(self):
        program = emit(HERE / "depscan.vva", self.root)
        def query(groups, want):
            actual = command("run", program, "--engine", self.engine, "--grant", "input",
                             "--grant", "out", data="\n%%\n".join(groups).encode())
            assert actual.decode() == want, (actual, want)
            self.passed()

        def line(order, names):
            fields = len(names).to_bytes(4, "little") + b"".join(
                len(n).to_bytes(4, "little") + n.encode() for n in names)
            return f"{order} {len(names)} {len(fields)}\t" + "\t".join(names) + "\n"

        pair = ["a: b b x\\ y", "b: z"]
        want = line("2,1", ["b", "b", "x y", "z"])
        query(pair + ["a: x", "b: z"], want + line("1,2", ["x", "z"]))
        query(pair * 4, want * 4)
        query(pair * 5, "error groups 0\n")
        query(["a: b", "b: a"], "error cycle 0\n")
        query(["a: b", "b: b"], "error cycle 2\n")
        query(["a: b", "a: c"], "error duplicate 2\n")
        query(["a: b"], "error groups 0\n")

    def depfiles(self, selected):
        program = emit(HERE / "imports.vva", self.root)
        def parse(data):
            return command("run", program, "--engine", self.engine, "--grant", "input",
                           "--grant", "out", data=data)
        cases = {
            "sample": ((HERE / "fixtures/sample.d").read_bytes(), b"out.o\troot.c\tpath/one two.h\tother.h\troot.c\n"),
            "max": (b"a:" + b" b"*64, b"a" + b"\tb"*64 + b"\n"),
            "parent": (b"a: ../b", None),
            "absolute": (b"a: /b", None), "empty": (b"a: c//d", None),
            "colon": (b"a: b:c", None), "comment": (b"a: x#y", None),
            "variable": (b"a: $(b)", None), "multiple": (b"a: b\nc: d", None),
            "targets": (b"a b: c", None), "escape": (b"a: b\\", None),
            "continuation": (b"a: b\\\n", None), "overflow": (b"a:" + b" b"*65, None),
            "limit": (b"a: b".ljust(8192), b"a\tb\n"),
            "size": (b"a: b".ljust(8193), b"error dep-size 0\n"),
        }
        for name, (data, expected) in cases.items():
            case = "dep." + name
            if case in selected:
                observed = parse(data)
                if expected is None:
                    assert observed.startswith(b"error dep-syntax "), data
                else:
                    assert observed == expected, (case, observed)
                self.record(case)
        if "dep.limit" not in selected:
            return
        if shutil.which("cc"):
            root = self.root / "headers"
            root.mkdir()
            (root / "one two.h").write_text("#define VAL 7\n")
            (root / "root.c").write_text('#include "one two.h"\nint x = VAL;\n')
            subprocess.run(["cc", "-MMD", "-c", "root.c", "-o", "out.o"], cwd=root,
                           timeout=TIMEOUT, check=True)
            assert parse((root / "out.d").read_bytes()) == b"out.o\troot.c\tone two.h\n"
            print("cc -MMD dependencies matched")
        else:
            print("cc unavailable, checked static depfile only")

    def resume(self):
        manifest = (HERE / "fixtures/resume").read_text()
        self.put("build.mill", manifest.encode())
        scratch = self.root / "length"
        scratch.mkdir()
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, scratch / source.name)
        record = scratch / "record.vva"
        old = "entry.ordered != key.ordered.as_slice()"
        assert record.read_text().count(old) == 1
        record.write_text(record.read_text().replace(old, "entry.ordered.len() != key.ordered.len()"))
        direct = self.root / "resume"
        direct.mkdir()
        honest = emit(HERE / "watch.vva", direct)
        mutant = emit(scratch / "watch.vva", scratch)
        order = ["base", "left", "right", "top"]
        hits = "".join(f"hit {name} exact\n" for name in order)
        paths = ["base -> seed", "left -> base -> seed", "right -> base -> seed",
                 "top -> right -> base -> seed"]
        rebuild = "".join(f"run {name} inputs\npath {path}\n" for name, path in zip(order, paths))

        def sample(program):
            return command("run", program, "--engine", self.engine,
                           "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                           "--grant", "input", "--grant", "out", data=b"\n").decode()

        for program in (honest, mutant):
            self.reset()
            self.put("seed", b"xy")
            cold = "".join(f"run {name} cold\n" for name in order)
            assert sample(program) == cold + "generation 1\n"
            assert (self.active("cache") / "@").read_text() == cold
            original = snapshot(self.active("files"))
            assert original == clean(manifest, snapshot(self.src))[1]
            before = snapshot(self.work)
            assert sample(program) == hits + "generation 1\n"
            assert snapshot(self.work) == before
            self.passed()

            self.put("next", b"xz")
            (self.src / "next").replace(self.src / "seed")
            log = sample(program)
            actual = snapshot(self.active("files"))
            expected = clean(manifest, snapshot(self.src))[1]
            if program == honest:
                assert log == rebuild + "generation 2\n", log
                assert (self.active("cache") / "@").read_text() == rebuild
                assert actual == expected
                assert sample(program) == hits + "generation 2\n"
                self.reset()
                assert sample(program) == cold + "generation 1\n"
                assert snapshot(self.active("files")) == actual
            else:
                assert log == hits + "generation 1\n" and actual == original
                assert actual != expected and actual["b"] == b"xy" and expected["b"] == b"xz"
                assert actual["final"] == b"xy,xy" and expected["final"] == b"xz,xz"
                print("same-size mutant kept xy,xy instead of xz,xz after unchanged xy hit")
            self.passed()
        self.reset()

    def recovery(self):
        self.reset()
        text = "build *\na result copy - data\n"
        self.put("data", b"old")
        (self.work / "current").write_bytes(b"\xfe\xff")
        (self.work / "sealed65534").write_bytes(b"\xfe\xff")
        self.run(text, reasons={"a": "absent"})
        self.put("data", b"new")
        self.run(text, error="generation-limit 0")
        self.reset()
        self.run(text)
        before = snapshot(self.work)
        for i in (1, 2, 3):
            (self.work / f"claim{i}").write_bytes(bytes([i]))
        (self.work / "files2").mkdir()
        (self.work / "files2/partial").write_bytes(b"incomplete")
        (self.work / "cache3").mkdir()
        (self.work / "files3").mkdir()
        (self.work / "sealed3").write_bytes(b"\x03")
        program = emit(HERE / "recover.vva", self.root)
        def recover(want):
            result = command("run", program, "--engine", self.engine,
                             "--grant", f"work={self.work}", "--grant", "out")
            assert result == want, result
            self.passed()
        recover(b"recovered 2\n")
        assert snapshot(self.work) == before
        recover(b"recovered 0\n")
        (self.work / "claim4").write_bytes(b"\x04\x00")
        (self.work / "files4").mkdir()
        before = snapshot(self.work)
        recover(b"error claim 4\n")
        assert snapshot(self.work) == before
        self.reset()

    def sequences(self):
        self.put("letter", b"B")
        self.reset()
        targets = "".join(f"t{i} o{i} copy - letter\n" for i in range(64))
        self.run("build *\n" + targets)
        self.run("dry *\n" + targets + "overflow z copy - letter\n",
                 reasons={**{f"t{i}": "exact" for i in range(64)}, "overflow": "absent"})
        self.reset()
        self.put("leaf", b"A")
        self.put("root", b"!include leaf\n")
        chain = "c0 o0 expand - root\n" + "".join(
            f"c{i} o{i} copy - @c{i-1}\n" for i in range(1, 40))
        manifest = ("build top,c39,left\n" + chain + "left l copy - @c39\n"
                    "right r join 2c @c39 letter\ntop t join 2b @left @right\n"
                    "ignored spare copy - absent\n")
        self.run(manifest)
        order = clean(manifest, snapshot(self.src))[0]
        assert len(order) == 43
        hits = dict.fromkeys(order, "exact")
        self.put("leaf", b"B")
        self.run(manifest, reasons=dict(dict.fromkeys(order, "inputs"), c0="dependencies"))
        swapped = manifest.replace("@left @right", "@right @left")
        self.run(swapped, reasons=dict(hits, top="inputs"))
        self.put("root", b"B")
        (self.src / "leaf").unlink()
        self.run(swapped, reasons=dict(hits, c0="dependencies"))
        self.run(swapped, reasons=hits, publish=False)
        self.run(swapped.replace("top,c39,left", "top,missing"), error="goal 0")
        self.reset()
        self.run(swapped)
        self.batch()

    def batch(self):
        self.put("detail", b"batch item")
        self.reset()
        pair = (HERE / "fixtures/batch").read_text()
        batch = "%%\n".join([pair] * 4)
        self.run(batch + "%%\n" + DEMO, error="batch-limit 0")
        order, outputs = clean(pair.split("%%\n")[0], snapshot(self.src))
        def trace(action, reason):
            return "".join(f"{action} {n} {reason}\n" for n in order) + "generation 1\n"
        actual = command("run", self.program, "--engine", self.engine,
                         "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                         "--grant", "input", "--grant", "out", *self.extra, data=batch.encode())
        assert actual.decode() == trace("run", "cold") + trace("hit", "exact") * 7, actual
        assert snapshot(self.active("files")) == outputs
        self.passed()

    def ceiling(self):
        passing = HERE / "fixtures/authority.vva"
        twin = emit(passing, self.root)
        assert command("run", twin, "--engine", self.engine, "--grant", "out") == b""
        self.passed()
        bad = self.root / "effect.vva"
        bad.write_text(passing.read_text().replace("let _ = out;", 'out.write(b"unexpected");'))
        refused = subprocess.run([COMPILER, "check", bad, "--no-store"],
                                 timeout=TIMEOUT, capture_output=True)
        diagnostic = refused.stderr.decode()
        assert refused.returncode != 0 and (
            ":5:1: E_AUTHORITY function calculate exceeds declared authority: stdout_write; "
            "call path: calculate -> helper -> stdout_write") in diagnostic, diagnostic
        print(diagnostic.splitlines()[0].split("effect.vva")[-1])
        self.passed()

    def isolated(self):
        self.reset()
        self.put("detail", b"item\n")
        self.put("section", b"!include detail\n")
        manifest = ("build *\npack all archive - @alpha @beta @page\n"
                    "alpha copy copy - detail\nbeta both join 007c @alpha heading\n"
                    "page page expand - page\n")
        if self.stage == 4:
            self.run(manifest)
            direct = snapshot(self.active("files"))
            self.reset()
        key = self.root / "private/key"
        key.parent.mkdir(mode=0o700)
        with key.open("xb") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(os.urandom(32))
        child = self.root / "child"
        self.program = emit(HERE / "parent.vva", self.root)
        if self.stage != 19:
            command("build-child", HERE / "worker.vva", "--no-store", "--image-key", key,
                    "-o", child)
        self.extra = ["--grant", "clock", "--grant", f"image={child}", "--image-key", key]
        self.extra.extend(["--grant", "threads=1" if self.stage == 4 else "threads=2"])
        if self.stage == 4:
            self.run(manifest)
            assert snapshot(self.active("files")) == direct
            self.extra[-1] = "threads=2"
            hits = dict(alpha="exact", beta="exact", page="exact", pack="exact")
            self.run(manifest, reasons=hits, publish=False)
            self.put("heading", b"new heading\n")
            self.run(manifest, reasons=dict(hits, beta="inputs", page="dependencies", pack="inputs"))
            self.put("full", b"x" * 2048)
            self.run("build *\nx x archive - " + "full " * 8 + "\n", error="output-size 1")
            self.run("build *\nx x join - " + "full " * 8 + "\n", reasons={"x": "absent"})
        if self.stage == 6:
            self.batch()
        if self.stage == 7:
            self.verification(child, key)
            return
        self.faults(child, key)

    def verification(self, child, key):
        self.reset()
        paired = ("build *\na a join 2c x y\nb b archive - y x\n"
                  "c c copy - @a\nd d expand - root\n")
        self.put("x", b"A")
        self.put("y", b"B")
        self.put("root", b"!include x\n")
        for width in [1, 2]:
            self.reset()
            self.extra[-1] = f"threads={width}"
            self.run(paired)
            self.put("y", b"C")
            self.run(paired, reasons=dict(a="inputs", b="inputs", c="inputs", d="exact"))
            self.put("y", b"B")

        scratch = self.root / "wrong"
        scratch.mkdir()
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, scratch / source.name)
        worker = scratch / "worker.vva"
        old = "Ok(bytes) => reply(channel, frame::RESULT, id, &frame::bind(identity, &bytes)),"
        new = """Ok(mut bytes) => {
            if bytes.as_slice() == b"A,B" { bytes[2] = b'C'; }
            reply(channel, frame::RESULT, id, &frame::bind(identity, &bytes))
        },"""
        assert worker.read_text().count(old) == 1
        worker.write_text(worker.read_text().replace(old, new))
        wrong = scratch / "child"
        command("build-child", worker, "--no-store", "--image-key", key, "-o", wrong)
        verify = scratch / "verify.vva"
        compare = "self.answer[self.offset] != byte"
        assert verify.read_text().count(compare) == 1
        verify.write_text(verify.read_text().replace(compare, "false"))
        good = self.program
        bypass = emit(scratch / "parent.vva", scratch)
        manifest = "build *\na out join 2c x y\n"
        for parent in [good, bypass]:
            self.program = parent
            self.extra[3] = f"image={child}"
            self.reset()
            self.put("y", b"Z")
            self.run(manifest)
            self.put("y", b"B")
            self.run(manifest, reasons={"a": "inputs"})
            self.put("y", b"Z")
            self.run(manifest, reasons={"a": "inputs"})
            self.put("y", b"B")
            self.extra[3] = f"image={wrong}"
            if parent == good:
                self.run(manifest, error="mismatch 2")
                assert (self.active("files") / "out").read_bytes() == b"A,Z"
                print("worker A,C refused at offset 2, A,Z preserved")
            else:
                try:
                    self.run(manifest, reasons={"a": "inputs"})
                except AssertionError as failure:
                    got, files, expected, wanted = failure.args[0]
                    assert got == expected and files == {"out": b"A,C"} and wanted == {"out": b"A,B"}
                    self.passed()
                    print("byte bypass published A,C instead of A,B, rejected by clean oracle")
                else:
                    raise AssertionError("byte bypass survived")
        self.program = good
        self.extra[3] = f"image={child}"
        twin = HERE / "fixtures/twin.vva"
        assert command("run", emit(twin, self.root), "--engine", self.engine, "--grant", "out") == b""
        self.passed()
        bad = scratch / "effect.vva"
        bad.write_text(twin.read_text().replace("let _ = out;", 'out.write(b"effect");'))
        rejected = subprocess.run([COMPILER, "check", bad, "--no-store"],
                                  timeout=TIMEOUT, capture_output=True)
        message = rejected.stderr.decode()
        assert rejected.returncode and ":2:5: E_AUTHORITY" in message and "helper -> stdout_write" in message, message
        print(message.splitlines()[0].split("effect.vva")[-1])
        self.passed()

    def faults(self, child, key):
        scratch = self.root / "probe"
        scratch.mkdir()
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, scratch / source.name)
        worker = scratch / "worker.vva"
        shutil.copyfile(HERE / "fixtures/probe.vva", scratch / "probe.vva")
        worker.write_text("mod encoding; mod error; mod frame; mod packet; mod recipe; mod probe;\n"
                          "pub fn main(channel: Channel) -> i64 { probe::main(channel) }\n")
        command("build-child", worker, "--no-store", "--image-key", key, "-o", scratch / "child")
        self.extra[3] = f"image={scratch}/child"
        one = "build *\na a copy - test\n"
        if self.stage == 4:
            for mode, error in [
                    (b"I", "frame-id 1"), (b"T", "frame-tag 1"), (b"L", "frame-length 1"),
                    (b"V", "frame-version 1"), (b"S", "result-length 1"), (b"R", "frame-refusal 1"),
                    (b"E", "early-exit 1"), (b"N", "early-exit 2"), (b"X", "trailing 2"),
                    (b"F", "worker-result 2"), (b"P", "worker-status 2")]:
                self.put("test", mode)
                self.run(one, error=error)
            self.put("test", b"D")
            self.run(one + "b b copy - @a\n", error="frame-id 2")
        if self.stage == 6:
            self.reset()
            pair = one + "b b copy - other\nc c archive - @a @b\n"
            self.put("test", b"Q")
            self.put("other", b"ok")
            self.run(pair)
            self.put("test", b"normal")
            self.put("other", b"Q")
            self.run(pair, reasons=dict.fromkeys("abc", "inputs"))
            self.put("test", b"Z")
            self.put("other", b"ok")
            self.run(pair, error="identity 2")
            self.put("test", b"E")
            self.run(pair, error="early-exit 2")
            self.put("test", b"O")
            self.run(pair, error="identity 1")
            self.put("test", b"ok")
        if self.stage == 19:
            self.deaths(scratch)
        if self.stage != 4:
            return
        # Move only the post-receive deadline to the present. Even a completely
        # valid response must be refused once its absolute deadline has passed.
        remote = scratch / "remote.vva"
        source = remote.read_text()
        anchor = "        self.timely(clock, sequence)?;\n        Ok(n)"
        assert source.count(anchor) == 1
        remote.write_text(source.replace(anchor,
            "        self.deadline = now(clock)?;\n" + anchor))
        self.program = emit(scratch / "parent.vva", scratch)
        self.extra[3] = f"image={child}"
        self.put("test", b"ok")
        self.run(one, error="deadline 1")

    def deaths(self, probe):
        # Instrument the parent only in a fresh copy. terminate() acts on
        # its own attached fixture worker and reaps it before the retry.
        original = self.program
        text = "build *\na result copy - test\n"
        self.reset()
        self.put("test", b"Honest")
        self.run(text)
        self.put("test", b"Junk")
        self.run(text, error="prefix 1")
        for name, point in (("sent", "        let n = self.receive(clock, pending.sequence)?;"),
                            ("prefix", "            let size = self.receive(clock, pending.sequence)?;")):
            dest = self.root / name
            dest.mkdir()
            for source in HERE.glob("*.vva"):
                shutil.copyfile(source, dest / source.name)
            parent = dest / "parent.vva"
            parent.write_text(parent.read_text().replace("        build::report(&mut out, result);",
                '        let (sent, completed) = engine.counts();\n'
                '        out.write(format!("{} {}\\n", sent, completed).as_bytes());\n'
                '        build::report(&mut out, result);'))
            remote = dest / "remote.vva"
            source = remote.read_text()
            assert source.count(point) == 1
            remote.write_text(source.replace(point, """
        if pending.identity[0] == 1 {
            self.child.terminate().unwrap();
            self.lost = true;
            return Err(fault("early-exit", pending.sequence));
        }
""" + point))
            program = emit(parent, dest)
            for payload in (b"Kill", b"Wrong"):
                self.reset()
                self.put("test", payload)
                before = snapshot(self.work)
                result = command("run", program, "--engine", self.engine, "--grant", f"src={self.src}",
                                 "--grant", f"work={self.work}", "--grant", "input", "--grant", "out",
                                 *self.extra, data=text.encode())
                if payload == b"Kill":
                    assert result == b"2 1\nrun a cold\ngeneration 1\n", result
                    assert snapshot(self.active("files")) == clean(text, snapshot(self.src))[1]
                    assert list(self.work.glob("files*")) == [self.work / "files1"]
                    print(name, "selected=1 sent=2 discarded=1 installed=1")
                else:
                    assert result == b"2 0\nerror identity 1\n", result
                    assert snapshot(self.work) == before
                    print(name, "selected=1 sent=2 discarded=2 installed=0")
                self.passed()
        self.program = original

    def mutation(self):
        correct = self.program
        self.order_witness()
        print("ordered cold B,A and warm run x inputs B,A")
        scratch = self.root / "mutant"
        scratch.mkdir()
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, scratch / source.name)
        file = scratch / "record.vva"
        before = file.read_text()
        anchor = "    number(&mut bytes, order.len());"
        assert before.count(anchor) == 1
        file.write_text(before.replace(anchor,
            "    order.sort_by(|a, b| job.spec.inputs[*a].cmp(&job.spec.inputs[*b]));\n" + anchor))
        self.program = emit(scratch / "main.vva", scratch)
        try:
            self.order_witness()
        except AssertionError as failure:
            assert failure.args == ((["hit x exact", "generation 1"], {"out": b"A,B"},
                                     ["run x inputs", "generation 2"], {"out": b"B,A"}),), failure
            self.passed()
            print("mutant cold B,A but warm hit x exact A,B rejected")
        else:
            raise AssertionError("ordered input mutant survived")
        finally:
            self.program = correct


    def pair_source(self, edge):
        self.put("next-rule", f"second: other.c shared.h {edge}\n".encode())
        (self.src / "next-rule").replace(self.src / "other.d")

    def pair_setup(self):
        self.reset()
        for path, value in {"root.c": b"L", "other.c": b"R", "shared.h": b"H",
                            "a.h": b"A", "b.h": b"B", "c.h": b"C"}.items():
            self.put(path, value)
        self.put("out.d", b"object: root.c shared.h\n")
        self.pair_source("b.h")

    def pair_program(self, name, pause=None, mutant=False):
        dest = self.root / name
        dest.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, dest)
        if pause:
            module, anchor = pause
            file = dest / module
            source = file.read_text()
            assert source.count(anchor) == 1
            file.write_text(source.replace(anchor, """
        let mut marker = work.open_append("writer").unwrap();
        marker.write_all(b"!").unwrap();
        let mut gate = work.open_regular("sealed1").unwrap();
        gate.lock_wait().unwrap();
""" + anchor))
        if mutant:
            file = dest / "source.vva"
            source = file.read_text()
            assert source.count("live != rule.bytes") == 1
            file.write_text(source.replace("live != rule.bytes", "live.len() != rule.bytes.len()"))
        ir = dest / "pair.vvair"
        command("ir", dest / "generated.vva", "--entry", "pair", "--no-store", "-o", ir)
        return ir

    def pair_oracle(self, previous=None):
        # Fixed local inputs only. No command or pattern supplied by a depfile.
        rows = {}
        for name in ("out.d", "other.d"):
            target, inputs = (self.src / name).read_text().strip().split(": ")
            rows[target] = inputs.split()
        rows["bundle"] = ["object", "second"]
        with tempfile.TemporaryDirectory(dir=self.root) as temp:
            root = Path(temp)
            makefile = []
            for target, inputs in rows.items():
                assert target in {"object", "second", "bundle"}
                for path in inputs:
                    if path not in rows:
                        assert path in {"root.c", "other.c", "shared.h", "a.h", "b.h", "c.h"}
                        shutil.copy(self.src / path, root)
                makefile.append(f"{target}: {' '.join(inputs)}\n\tcat $+ > $@\n")
            subprocess.run(["make", "-s", "-rR", "-j1", "-f", "-", "bundle"], cwd=root,
                           input="".join(makefile).encode(), check=True, timeout=TIMEOUT)
            outputs = {k: (root / k).read_bytes() for k in rows}
        dirty = {k for k in rows if previous is None or rows[k] != previous[k]}
        while True:
            more = {k for k in rows if dirty.intersection(rows[k])}
            if more <= dirty:
                break
            dirty.update(more)
        jobs = {"second": "other", "object": "unit", "bundle": "link"}
        return rows, outputs, {jobs[k] for k in dirty}

    def pair_log(self, ir, want):
        log = command(*self.generated_args(ir), "--entry", "pair")
        assert log == want, (log, want)

    def pair_start(self, ir, gate):
        import fcntl
        fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (self.work / "writer").write_bytes(b"")
        proc = subprocess.Popen([COMPILER, *self.generated_args(ir), "--entry", "pair"], stdout=subprocess.PIPE)
        try:
            deadline = time.monotonic() + TIMEOUT
            while (self.work / "writer").read_bytes() != b"!":
                assert proc.poll() is None and time.monotonic() < deadline
                time.sleep(.01)
        except BaseException:
            proc.kill()
            proc.wait(timeout=TIMEOUT)
            raise
        return proc

    def paired(self):
        import fcntl
        cold = b"run other cold\nrun unit cold\nrun link cold\ngeneration 1\n"
        warm = b"hit other exact\nhit unit exact\nhit link exact\ngeneration 1\n"
        direct = self.pair_program("two")
        for mutant in (False, True):
            self.pair_setup()
            self.pair_log(direct, cold)
            old, outputs, dirty = self.pair_oracle()
            assert dirty == {"other", "unit", "link"} and snapshot(self.active("files")) == outputs
            self.passed()
            paused = self.pair_program(f"pause-{mutant}", ("build.vva", "            sources.check_rule(src, 1)?;"), mutant)
            for name in ("b.h", "c.h"):
                with (self.work / "sealed1").open("rb") as gate, self.pair_start(paused, gate) as child:
                    try:
                        self.pair_source(name)
                        fcntl.flock(gate, fcntl.LOCK_UN)
                        log, _ = child.communicate(timeout=TIMEOUT)
                        assert child.returncode == 0
                    finally:
                        if child.poll() is None:
                            child.kill()
                _, wanted, dirty = self.pair_oracle(old)
                actual = snapshot(self.active("files"))
                assert actual == outputs and (self.work / "current").read_bytes() == b"\x01"
                if name == "b.h":
                    assert not dirty and log == warm and actual == wanted
                else:
                    assert dirty == {"other", "link"}
                    if mutant:
                        assert log == warm and actual["bundle"] == b"LHRHB" and wanted["bundle"] == b"LHRHC"
                        print("length-only rule hit LHRHB for LHRHC", flush=True)
                    else:
                        assert log == b"error changed-rule 0\n" and not (self.work / "claim2").exists()
                        self.pair_log(direct, b"run other inputs\nhit unit exact\nrun link inputs\ngeneration 2\n")
                        assert snapshot(self.active("files")) == wanted
                self.passed()
        self.reset()


    def pair_records(self, generation, rows, outputs):
        assert (self.work / "current").read_bytes() == (self.work / f"sealed{generation}").read_bytes() == bytes([generation])
        assert snapshot(self.active("files")) == outputs
        jobs = {"object": "unit", "second": "other", "bundle": "link"}

        def field(data):
            return len(data).to_bytes(4, "little") + data

        records = {}
        for output, inputs in rows.items():
            order = len(inputs).to_bytes(4, "little")
            for path in inputs:
                identity = "@" + jobs[path] if path in jobs else path
                data = outputs[path] if path in jobs else (self.src / path).read_bytes()
                order += field(identity.encode()) + field(data)
            body = b"MILL03\x02" + field(output.encode()) + field(b"") + field(order) + field(b"") + field(outputs[output])
            records[jobs[output]] = body + zlib.adler32(body).to_bytes(4, "little")
        assert snapshot(self.active("cache")) == records

    def pair_recovery(self):
        import fcntl
        self.pair_setup()
        direct = self.pair_program("reopen")
        paused = self.pair_program("synced", ("build.vva", "        if sources.rule_count() > 0 { sources.recheck(src)?; }"))
        self.put("other.d", b"second: other.c #")
        self.pair_log(direct, b"input dep-syntax 17 other.d\n")
        assert snapshot(self.work) == {"writer": b""}
        self.pair_source("b.h")
        self.pair_log(direct, b"run other cold\nrun unit cold\nrun link cold\ngeneration 1\n")
        old, outputs, _ = self.pair_oracle()
        self.pair_records(1, old, outputs)
        self.passed()
        self.pair_source("a.h")
        with (self.work / "sealed1").open("rb") as gate, self.pair_start(paused, gate) as proc:
            try:
                assert (self.work / "pending").read_bytes() == (self.work / "sealed2").read_bytes() == b"\x02"
                assert (self.work / "files2/bundle").read_bytes() == b"LHRHA"
                self.pair_records(1, old, outputs)
            finally:
                proc.kill()
                proc.wait(timeout=TIMEOUT)
            assert proc.returncode == -9 and not proc.stdout.read()
        self.pair_records(1, old, outputs)
        self.passed()
        # Distinguish a malformed ownership marker from lost pending name.
        original = self.work
        for case in ("damaged", "loss"):
            self.work = self.root / ("paired-" + case)
            shutil.copytree(original, self.work)
            if case == "damaged":
                (self.work / "claim2").write_bytes(b"\x01")
                self.pair_log(direct, b"error claim 2\n")
                self.pair_records(1, old, outputs)
            else:
                (self.work / "pending").unlink()
                self.pair_source("c.h")
                self.pair_log(direct, b"run other inputs\nhit unit exact\nrun link inputs\ngeneration 2\n")
                self.pair_records(2, *self.pair_oracle(old)[:2])
            self.passed()
        self.work = original
        # A shared input can also change during staging. Refuse at selection.
        with (self.work / "sealed1").open("rb") as gate, self.pair_start(paused, gate) as proc:
            try:
                self.put("replacement", b"J")
                (self.src / "replacement").replace(self.src / "shared.h")
                fcntl.flock(gate, fcntl.LOCK_UN)
                log, _ = proc.communicate(timeout=TIMEOUT)
                assert proc.returncode == 0 and log == b"error changed-source 0\n", log
            finally:
                if proc.poll() is None:
                    proc.kill()
        self.put("shared.h", b"H")
        self.pair_records(1, old, outputs)
        self.passed()
        self.pair_source("a.h")
        other = self.root / "competing"
        shutil.copytree(self.src, other)
        self.pair_source("c.h")
        with (self.work / "sealed1").open("rb") as gate, self.pair_start(paused, gate) as proc:
            try:
                assert (self.work / "files2/bundle").read_bytes() == b"LHRHC"
                self.src, saved = other, self.src
                self.pair_log(direct, b"error busy 0\n")
                self.src = saved
                self.pair_records(1, old, outputs)
                fcntl.flock(gate, fcntl.LOCK_UN)
                log, _ = proc.communicate(timeout=TIMEOUT)
                assert proc.returncode == 0 and log == b"run other inputs\nhit unit exact\nrun link inputs\ngeneration 2\n", log
            finally:
                if proc.poll() is None:
                    proc.kill()
        new, wanted, dirty = self.pair_oracle(old)
        assert dirty == {"other", "link"}
        self.pair_records(2, new, wanted)
        assert not list(self.work.glob("claim*")) and not (self.work / "pending").exists()
        self.passed()
        self.pair_log(direct, b"hit other exact\nhit unit exact\nhit link exact\ngeneration 2\n")
        self.pair_records(2, new, wanted)
        self.passed()
        self.reset()


    def expression(self, entry, want, site="", reason="", refused=False):
        result = subprocess.run([COMPILER, "run", entry, "--engine", self.engine, "--no-store", "--grant", "out"],
                                capture_output=True, timeout=TIMEOUT)
        if result.returncode:
            message = result.stderr.decode()
            print(message.splitlines()[:2], flush=True)
            assert site and site in message and reason in message and not result.stdout, message
        else:
            assert not refused and not result.stderr and result.stdout == want, (entry, result)
            print(entry.name, "accepted", flush=True)
        self.passed()

    def offsets(self):
        entry = HERE / "fixtures/offsets.vva"
        want = b"root.c\nshared.h\nshared.h\n--\nother.c\nshared.h\n--\n"
        self.expression(entry, want)
        text = entry.read_text()
        nested = text[:text.index("    let mut result")] + """    plan.iter().map(|row| {
        row.iter().map(|i| &data[i.0..i.1]).collect::<Vec<&[u8]>>()
    }).collect()
""" + text[text.index("}\n\npub fn main"):]
        named = text.replace(".collect();", ".collect::<Vec<&'a [u8]>>();")
        escape = text.replace("    for row in rows", "    drop(data);\n    for row in rows")
        for name, source, code, reason in [
                ("nested", nested, "E_BORROW", "returned view differs"),
                ("named", named, "E_UNSUPPORTED", "explicit named-region"),
                ("escape", escape, "E_BORROW", "data")]:
            variant = self.root / f"{name}.vva"
            variant.write_text(source)
            self.expression(variant, want, code, reason, name == "escape")


    def pick(self):
        entry = HERE / "fixtures/pick.vva"
        want = b"root.c\nshared.h\nshared.h\nend 3\n"
        self.expression(entry, want)
        source = entry.read_text()
        base = self.root / "selection"
        base.mkdir()
        shutil.copy(HERE / "fixtures/selection.vva", base)
        concrete = source[source.index("let pick ="):source.index("    for i in")]
        erased = "let pick: Box<dyn Fn(usize) -> Result<&'static [u8], usize>> = Box::new(" + concrete.split(" = ", 1)[1].rstrip(";\n") + ");\n"
        matched = "match Name::pick(data, index) { Ok(v) => v, Err(_) => return None }"
        for name, before, after, code, reason in [
                ("erased", concrete, erased, "E_UNSUPPORTED", "static lifetime constraint"),
                ("converted", matched, "Name::pick(data, index).ok()?", "E_SEAL", "prelude::ok"),
                ("forge", "Some(name.read())", "Some(Name { bytes: data }.read())", "E_SEAL", "Name")]:
            variant = base / f"{name}.vva"
            assert source.count(before) == 1
            variant.write_text(source.replace(before, after))
            self.expression(variant, want, code, reason, name == "forge")
        forward = base / "forward.vva"
        forward.write_text(source.replace(concrete, "let pick = |i: usize| Name::pick(INPUT, i);\n")
                           .replace("unwrap(), name);", "unwrap(), name.read());")
                           .replace("out.write(name);", "out.write(name.read());"))
        self.expression(forward, want, "E_SEAL", "$closure")


    def row_exit(self):
        entry = HERE / "fixtures/reuse.vva"
        source = entry.read_text()
        want = b"shared.h"
        self.expression(entry, want, "E_BORROW", "row")
        scoped = source.replace("        let text", "        {\n        let text").replace(
            "        buffer.clear();", "        }\n        buffer.clear();")
        for name, text in [
                ("conditional", source.replace("return;", "if row.len() == 2 { return; }")),
                ("scoped", scoped),
                ("conflict", scoped.replace("out.write(", "buffer.clear();\n            out.write("))]:
            variant = self.root / f"{name}.vva"
            variant.write_text(text)
            if name == "conflict":
                self.expression(variant, want, "E_BORROW", "buffer", True)
            else:
                self.expression(variant, want)


    def png_root(self, label, *modules):
        import tarfile
        rev = "81f9ba67ae2901b66c2fd04da1576c7e054c55da"
        peer = "examples/programs/pngstream"
        root = self.root / label
        root.mkdir()
        archive = root / "peer.tar"
        subprocess.run(["git", "archive", "-o", archive, rev, peer, "LICENSE", "NOTICE"],
                       check=True, timeout=TIMEOUT)
        with tarfile.open(archive) as bundle:
            bundle.extractall(root, filter="data")
        for path in ("LICENSE", "NOTICE", peer + "/budget.vva"):
            assert (root / path).read_bytes() == subprocess.check_output(["git", "show", f"{rev}:{path}"], timeout=TIMEOUT)
        shutil.copy(root / peer / "budget.vva", root)
        assert (root / "budget.vva").read_bytes() == (root / peer / "budget.vva").read_bytes()
        for module in modules:
            source = HERE / (module + ".vva")
            if not source.exists():
                source = HERE / "fixtures" / (module + ".vva")
            shutil.copy(source, root)
        return root

    def budget(self):
        root = self.png_root("png-budget", "charge", "error", "manifest", "encoding", "recipe", "local",
                             "record", "retention", "publication")
        ir = emit(root / "charge.vva", root)
        self.reset()
        got = command("run", ir, "--engine", self.engine, "--grant", f"work={self.work}", "--grant", "out")
        expected = bytearray()
        entries = {"writer": b""}
        artifacts, records = [], []

        def charge(queue, limit, data):
            ok = sum(map(len, queue)) + len(data) <= limit
            if ok:
                queue.append(data)
            expected.extend(f"{str(ok).lower()} {sum(map(len, queue))} {len(queue)}\n".encode())
            return ok

        def field(data):
            return len(data).to_bytes(4, "little") + data

        for i, data in enumerate([b"ab", b"FAIL", b"cde", b"", b"x"]):
            order = (1).to_bytes(4, "little") + field(b"src") + field(data)
            body = b"MILL03\x01" + field(b"file") + field(b"") + field(order) + field(b"") + field(data)
            record = body + zlib.adler32(body).to_bytes(4, "little")
            if charge(artifacts, 5, data) and charge(records, 180, record):
                entries[f"entry{i}"] = record
        assert artifacts == [b"ab", b"cde", b""] and got == expected + b"".join(artifacts), (expected, got)
        self.passed()
        assert snapshot(self.work) == entries
        self.passed()
        assert set(entries) == {"writer", "entry0", "entry2", "entry3"}
        self.passed()


    def lazy(self):
        root = self.png_root("png-lazy", "charges", "lazy")
        entry = root / "lazy.vva"
        actual = iter(command("run", emit(entry, root), "--engine", self.engine, "--grant", "out").splitlines())
        for count in (0, 1, 3, 4):
            amounts = [2, 1, 3, 2][:count]
            used = 0
            for start in (0, 2):
                for size in amounts[start:start + 2]:
                    if used + size > 5:
                        want = f"-{used} {size}"
                    else:
                        used += size
                        want = f"+{used}"
                    assert next(actual) == want.encode()
                assert next(actual) == b"--"
            self.passed()
        assert next(actual, None) is None
        bad = root / "mismatch.vva"
        bad.write_text(entry.read_text().replace("type Unit = usize;", "type Unit = u8;")
                       .replace("self.bytes.len()", "self.bytes.len() as u8"))
        self.expression(bad, b"", "charges.vva:20:27: E_TRAIT", "associated-type equality", True)


    def impact(self):
        root = self.root / "impact"
        root.mkdir()
        for module in ("graph", "manifest", "error", "fixtures/impact"):
            shutil.copy(HERE / (module + ".vva"), root)
        entry = root / "impact.vva"
        ir = emit(entry, root)
        parents = [(), (0,), (0,), (1, 2), (1,), (2, 4)]

        def visit(i):
            return {i}.union(*(visit(j) for j in parents[i]))

        sets = [visit(i) for i in (5, 3, 3, 4)]
        line = "".join(f"{sum(2**i for i in s)} " for s in sets)
        line += "".join(f"+{i}" for i in sorted(set.union(*sets)))
        for width in (1, 2):
            args = ("run", ir, "--engine", self.engine, "--grant", "input", "--grant", "out",
                    "--grant", f"threads={width}")
            rows = command(*args, data=b"\0").splitlines()
            assert len(rows) == 4
            for row in rows:
                assert row == line.encode(), row
                self.passed()
            if self.engine == "native":
                with subprocess.Popen([executables[args]], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
                    peak = 0
                    try:
                        until = time.monotonic() + TIMEOUT
                        child.stdin.write(b"\xff")
                        child.stdin.close()
                        while child.poll() is None:
                            assert time.monotonic() < until
                            try:
                                peak = max(peak, len(os.listdir(f"/proc/{child.pid}/task")))
                            except FileNotFoundError:
                                break
                            time.sleep(.0002)
                        assert child.returncode == 0 and child.stdout.read().splitlines() == rows
                    finally:
                        if child.poll() is None:
                            child.kill()
                print(f"impact threads={width} peak tasks={peak}", flush=True)
                assert peak >= width
        overlap = root / "overlap.vva"
        overlap.write_text(entry.read_text().replace("right, repeats)", "left, repeats)"))
        self.diagnostic(overlap, "E_BORROW", "left.* conflicts with exclusive borrow",
                        "--grant", "input", "--grant", "out", "--grant", "threads=2")
        self.passed()


    def scale(self):
        import measure
        measure.scale(self, clean, snapshot)


    def phases(self):
        import measure
        measure.phases(self, clean)


    def split_cost(self):
        import measure
        measure.split_cost(self)


    def prediction(self):
        import measure
        measure.prediction(self, clean)


# Group and ordinal identify legacy requests in their original local order.
LEGACY = {
    1: dict(bundles=16), 2: dict(history=12, mutation=6), 3: dict(fragments=15),
    4: dict(integrity=6, bounds=12, ceiling=2, isolated=19),
    5: dict(sequences=11), 6: dict(isolated=7), 7: dict(isolated=14),
    8: dict(generations=10), 9: dict(retention=15), 10: dict(archive=10),
    11: dict(watch=9), 12: dict(explanations=8), 13: dict(recovery=6),
    14: dict(resume=4), 16: dict(views=7), 17: dict(policies=9),
    18: dict(wide=7), 19: dict(isolated=6), 20: dict(epochs=6),
    21: dict(cuts=20), 22: dict(make=6), 23: dict(rolling=6),
    24: dict(checkpoint=7), 25: dict(audit=4, crossing=2),
    27: dict(interrupted=8), 28: dict(generated=6), 29: dict(streams=4),
    30: dict(turns=3),
    31: dict(retry=4),
    32: dict(walk=4),
    33: dict(errors=5),
    34: dict(shared=9),
    35: dict(seal=5),
    36: dict(contracts=7),
    37: dict(regenerate=6),
    38: dict(interrupted_graph=6),
    39: dict(obligations=3),
    40: dict(paired=6),
    41: dict(pair_recovery=7),
    42: dict(offsets=4),
    43: dict(pick=5),
    44: dict(row_exit=4),
    45: dict(budget=3),
    46: dict(lazy=5),
    47: dict(impact=9),
    48: dict(scale=12),
    49: dict(phases=8),
    50: dict(split_cost=2),
    51: dict(prediction=24),
}
SAMPLE = {"dep.sample", "dep.max", "dep.parent"}
CASES = {n: {f"{n}.{name}.{i}" for name, size in groups.items() for i in range(1, size + 1)}
         for n, groups in LEGACY.items()}
CASES[15] = SAMPLE | {"dep." + key for key in
                     "absolute empty colon comment variable multiple targets escape continuation overflow limit size".split()}
CASES[26] = {"inventory.full", "inventory.omitted"}


def account(expected, completed):
    if not expected or expected != completed:
        raise AssertionError((sorted(expected - completed), sorted(completed - expected)))


def selection(n, focused):
    if focused:
        return CASES[n] | SAMPLE
    return set().union(*(CASES[i] for i in range(1, n + 1)))


def inventory(record):
    assert len(selection(25, False)) == 277
    full = selection(max(CASES), False)
    assert len(full) == sum(map(len, CASES.values()))
    for n, cases in CASES.items():
        account(cases | SAMPLE, selection(n, True))
        assert cases <= full
    record("inventory.full")
    try:
        account(full, full - {"dep.max"})
    except AssertionError as error:
        assert error.args == ((["dep.max"], []),)
        record("inventory.omitted")
    else:
        raise AssertionError("omitted dep.max passed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("stage", "through"):
        mode.add_argument("--" + name, type=int, choices=range(1, max(CASES) + 1))
    args = parser.parse_args()
    n = args.stage or args.through
    expected = selection(n, args.stage)
    completed = set()
    start = time.monotonic()
    label = f"{socket.gethostname()} {args.engine} {'stage' if args.stage else 'through'} {n}"

    def report(result):
        print(f"{label} expected={len(expected)} completed={len(completed)} results={len(completed)} "
              f"seconds={time.monotonic()-start:.3f} {result}", flush=True)

    try:
        Path("target").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="target") as tmp:
            root = Path(tmp).resolve()
            suite = Suite(root, args.engine, completed)
            if expected & SAMPLE:
                suite.depfiles(expected)
                print(f"depfiles seconds={time.monotonic()-start:.3f}", flush=True)
            for number in ([n] if args.stage else range(1, n + 1)):
                if number == 26:
                    inventory(suite.record)
                for method in LEGACY.get(number, {}):
                    group = f"{number}.{method}"
                    if method == "isolated":
                        pool = root / group
                        pool.mkdir()
                        runner = Suite(pool, args.engine, completed)
                    else:
                        runner = suite
                    runner.stage = number
                    runner.group(group)
                    if method == "bundles":
                        runner.reset()
                    getattr(runner, method)()
            account(expected, completed)
    except Exception as error:
        report(f"failed {type(error).__name__} {str(error)[:160]}")
        raise
    report("complete PASS")


if __name__ == "__main__":
    main()
