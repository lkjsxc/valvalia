"""Independent clean builder and observable history checks for Build Mill."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]
DEMO = (HERE / "fixtures/demo").read_text()
DIAMOND = DEMO + "extra spare copy - unused\n"


def command(*args, data=b""):
    result = subprocess.run([COMPILER, *args], input=data, capture_output=True, timeout=30)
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


def clean(manifest, files):
    header, *rows = manifest.splitlines()
    goal = header.split()[1]
    targets = {}
    for row in rows:
        name, output, recipe, option, *inputs = row.split()
        targets[name] = (output, recipe, option, inputs)
    needed = set()

    def visit(name):
        if name not in needed:
            needed.add(name)
            for item in targets[name][3]:
                if item.startswith("@"):
                    visit(item[1:])

    for name in targets if goal == "*" else [goal]:
        visit(name)
    outputs, results = {}, {}
    while needed:
        ready = [name for name in needed if all(
            not item.startswith("@") or item[1:] in results for item in targets[name][3])]
        name = min(ready)
        needed.remove(name)
        file, kind, option, inputs = targets[name]
        parts = [results[x[1:]] if x.startswith("@") else files[x] for x in inputs]
        if kind == "archive":
            data = b"".join(len(x).to_bytes(2, "little") + x for x in parts)
        elif kind == "join":
            data = (b"" if option == "-" else bytes.fromhex(option)).join(parts)
        else:
            assert kind == "copy" and len(parts) == 1
            data = parts[0]
        results[name] = outputs[file] = data
    return list(results), outputs


class Suite:
    def __init__(self, root, engine, program):
        self.root = root
        self.engine = engine
        self.program = program
        self.count = 0
        self.src = root / "src"
        self.work = root / "work"
        shutil.copytree(HERE / "fixtures/src", self.src)
        self.reset()

    def reset(self):
        if self.work.exists():
            shutil.rmtree(self.work)
        self.work.mkdir()

    def put(self, path, data):
        dest = self.src / path
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(data)

    def run(self, manifest, *, error=None, reasons=None, publish=True):
        files = snapshot(self.src)
        before = snapshot(self.work)
        current = before.get("current", b"\0")[0]
        actual = command("run", self.program, "--engine", self.engine,
                         "--grant", f"src={self.src}", "--grant", f"work={self.work}",
                         "--grant", "input", "--grant", "out", data=manifest.encode()).decode()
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
                generation = 2 if current == 1 else 1
            if not dry:
                assert after["current"] == bytes([generation])
                observed = snapshot(self.work / f"files{generation}")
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
        self.count += 1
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
        return {}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", required=True, type=int, choices=[1])
    args = parser.parse_args()
    expected = {1: 16}[args.through]
    Path("target").mkdir(exist_ok=True)
    suite = None
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        root = Path(tmp).resolve()
        try:
            suite = Suite(root, args.engine, emit(HERE / "main.vva", root))
            suite.bundles()
            assert suite.count == expected
        except Exception as error:
            count = suite.count if suite else 0
            print(f"{args.engine} through {args.through} expected={expected} completed={count} "
                  f"results={count} failed {type(error).__name__}", flush=True)
            raise
        print(f"{args.engine} through {args.through} expected={expected} completed={suite.count} "
              f"results={suite.count} complete PASS")


if __name__ == "__main__":
    main()
