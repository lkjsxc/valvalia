"""Reproduce the frozen answers with rustc, independently of valvalia."""

import hashlib
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from grammar import rows

VERSION = "rustc 1.101.0 (4fe83d837 2026-12-22)"
TABLE = Path(__file__).with_name("rustc.tsv")


def digest(row):
    return hashlib.sha256(row.source.encode()).hexdigest()


def batch(cases, work):
    # Share only identical declaration lists. Recompile the survivors so a
    # coherence error cannot mask a later type error in another module.
    while cases:
        lines, owners, calls = [], {}, []
        groups = {}
        for row in cases:
            header, body = row.source.split("fn probe()")
            groups.setdefault(header, []).append((row.name, body))
        order = []
        for i, (header, probes) in enumerate(groups.items()):
            lines.append(f"mod m{i} {{")
            for line in header.splitlines():
                lines.append(line)
                owners[len(lines)] = [name for name, _ in probes]
            for j, (name, body) in enumerate(probes):
                lines.append(f"pub fn p{j}()" + body.rstrip())
                owners[len(lines)] = [name]
                order.append(name)
                calls.append(f'println!("{{}}", m{i}::p{j}());')
            lines.append("}")
        lines.append("fn main() { " + " ".join(calls) + " }")
        (work / "check.rs").write_text("\n".join(lines))
        p = subprocess.run(["rustc", "--edition=2024", "-Awarnings", "--error-format=short",
                            "check.rs"], cwd=work, text=True, capture_output=True, timeout=90)
        if p.returncode == 0:
            values = subprocess.check_output([work / "check"], text=True, timeout=30).splitlines()
            if len(values) != len(cases) or any(v not in ("1", "2", "3", "4", "9", "300") for v in values):
                raise ValueError(values)
            yield from zip(order, values)
            return
        errors = {}
        for line in p.stderr.splitlines():
            if line.startswith("error: aborting due to "):
                continue
            m = re.match(r"check.rs:(\d+):\d+: error\[(E\d+)\]", line)
            if not m or p.returncode != 1:
                raise ValueError(p.stderr[:1000])
            for name in owners[int(m[1])]:
                errors.setdefault(name, set()).add(m[2])
        if not errors:
            raise ValueError(p.stderr)
        for name, codes in errors.items():
            yield name, ",".join(sorted(codes))
        cases = [r for r in cases if r.name not in errors]


def freeze():
    version = subprocess.check_output(["rustc", "--version"], text=True).strip()
    if version != VERSION:
        raise ValueError(f"expected {VERSION}, found {version}")
    cases = list(rows())
    answers = {}
    with TemporaryDirectory() as work:
        for i in range(0, len(cases), 280):
            answers.update(batch(cases[i:i+280], Path(work)))
    print(f"# {version}, edition 2024")
    print("case\tsource_sha256\trustc")
    for row in cases:
        print(row.name, digest(row), answers[row.name], sep="\t")
    print(f"complete {len(answers)}/{len(cases)} answers", file=sys.stderr)


if __name__ == "__main__":
    freeze()
