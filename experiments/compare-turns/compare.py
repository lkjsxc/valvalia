"""Expand a file of compare_turns requests into an ordinary valvalia driver."""

from dataclasses import dataclass
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
IDENT = r"[A-Za-z_][A-Za-z_0-9]*"
REQUEST = re.compile(
    rf'\s*#\[compare_turns\(\s*({IDENT})\s*,\s*({IDENT})\s*,\s*'
    rf'driver\s*=\s*({IDENT})\s*,\s*replies\s*=\s*"([a-zA-Z0-9.]+)"\s*,\s*'
    rf'depth\s*=\s*([0-9]+)\s*(,\s*cleanup\s*)?\)\]\s*fn\s+({IDENT})\s*\(\s*\)\s*;'
)


@dataclass(frozen=True)
class Request:
    name: str
    left: str
    right: str
    driver: str
    replies: str
    depth: int
    cleanup: bool


def parse(source):
    requests = []
    names = set()
    pos = 0
    while pos < len(source):
        if source[pos].isspace():
            pos += 1
            continue
        match = REQUEST.match(source, pos)
        if not match:
            line = source.count("\n", 0, pos) + 1
            raise ValueError(f"invalid compare_turns request on line {line}")
        left, right, driver, replies, depth, cleanup, name = match.groups()
        if name in names or len(set(replies)) != len(replies):
            raise ValueError(f"{name} repeats a request name or a reply")
        requests.append(Request(name, left, right, driver, replies, int(depth), bool(cleanup)))
        names.add(name)
        pos = match.end()
    if not requests:
        raise ValueError("no requests")
    return requests


def probe(request, function):
    if request.cleanup:
        return f"""{{
        let log = std::cell::RefCell::new(String::new());
        let value = {request.driver}(suspend {function}(_, &log), choices, &log);
        match value {{
            Some(result) => Some((result, log.into_inner())),
            None => None,
        }}
    }}"""
    return f"""match {request.driver}(suspend {function}(_), choices) {{
        Some(result) => Some((result, String::new())),
        None => None,
    }}"""


def wrappers(program, requests, choice="u8", dispatch="compare"):
    parts = [program, (HERE / "search.vva").read_text(), f"const COMPARISONS: usize = {len(requests)};"]
    for request in requests:
        parts.append(f"""#[authority()]
fn {request.name}(choices: &[{choice}]) -> (Answer, Answer) {{
    let left = {probe(request, request.left)};
    let right = {probe(request, request.right)};
    (left, right)
}}""")
    arms = "\n".join(f"        {i} => {r.name}(choices)," for i, r in enumerate(requests))
    parts.append(f"""#[authority()]
fn {dispatch}(index: usize, choices: &[{choice}]) -> (Answer, Answer) {{
    match index {{
{arms}
        _ => panic!("unknown comparison"),
    }}
}}

""")
    return "\n\n".join(parts)


def expand(program, requests):
    calls = "\n".join(f'    search(&mut out, {i}, b"{r.replies}", {r.depth});'
                      for i, r in enumerate(requests))
    return wrappers(program, requests) + f"""fn main(mut out: Stdout) {{
{calls}
}}
"""


def run_program(compiler, source_text, folder, inspect, read_search, data=b""):
    """Compile once. Search, then replay one selected word per query on each engine."""
    import filecmp
    import hashlib
    import subprocess
    from reader import check_replay, require

    compiler = str(Path(compiler).resolve(strict=True))
    source = folder / "expanded.vva"
    ir = folder / "expanded.vvair"
    source.write_text(source_text)

    def invoke(*args, data=b"", save=None):
        with (folder / (save or "compiler.out")).open("wb") as output:
            subprocess.run([compiler, *args, "--no-store", "--no-opt"], input=data, stdout=output,
                           cwd=folder, check=True)

    def digest(path):
        path = Path(path)
        with path.open("rb") as stream:
            print(path.name, path.stat().st_size, hashlib.file_digest(stream, "sha256").hexdigest())

    print("artifacts", folder, flush=True)
    digest(compiler)
    digest(source)
    invoke("ir", source.name, "-o", ir.name)
    invoke("check", ir.name)
    digest(ir)
    for site in inspect(ir.read_text()):
        print(site)

    def run_both(entry, data, read):
        grants = ["--grant", "out"]
        if data:
            grants += ["--grant", "input"]
        previous = None
        for engine in ("interpreter", "native"):
            name = f"{entry}.{engine}"
            invoke("run", ir.name, "--entry", entry, "--engine", engine, *grants, data=data, save=name)
            path = folder / name
            digest(path)
            with path.open("rb") as stream:
                result = read(stream)
            if previous is not None:
                require(filecmp.cmp(previous, path, shallow=False), f"engine disagreement in {entry}")
            previous = path
        return result

    if data:
        (folder / "main.in").write_bytes(data)
        digest(folder / "main.in")
    results = run_both("main", data, read_search)
    words = "".join(result.selected.word + "\n" for result in results).encode()
    (folder / "replay.in").write_bytes(words)
    digest(folder / "replay.in")
    run_both("replay", words, lambda s: check_replay(s, results))

    # Keep the bytes that actually ran separately from the CLI's native route.
    invoke("build", ir.name, "--entry", "replay", "--grant", "out", "--grant", "input", "-o", "replay")
    digest(folder / "replay")
    standalone = subprocess.run([str(folder / "replay")], input=words, capture_output=True, check=True)
    require(not standalone.stderr and standalone.stdout == (folder / "replay.native").read_bytes(),
            "standalone replay disagreement")
    return results


def execute(compiler, program, requests, folder, check_row=None):
    from reader import bindings, reduce_search

    results = run_program(compiler, expand(program, requests), folder,
                          lambda ir: bindings(ir, requests),
                          lambda stream: reduce_search(stream, requests, check_row))
    for request, result in zip(requests, results, strict=True):
        print(f"{request.name} {request.left}/{request.right} under {request.driver} "
              f"table={request.replies!r} depth={request.depth} {result.verdict} "
              f"searched={result.total} pending={result.pending} "
              f"pending_at_bound={result.frontier_pending} replay={result.selected}")
    return results


def main():
    import argparse
    import tempfile

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("program", type=Path)
    parser.add_argument("requests", type=Path)
    args = parser.parse_args()
    requests = parse(args.requests.read_text())
    with tempfile.TemporaryDirectory(dir=".") as folder:
        results = execute(args.compiler, args.program.read_text(), requests, Path(folder).resolve())
    print(f"complete {len(results)}/{len(requests)} comparisons, two engines, standalone replay")
    if any(r.verdict == "refused" for r in results):
        return 1
    return 2 if any(r.verdict == "unknown" for r in results) else 0


if __name__ == "__main__":
    import subprocess
    import sys

    try:
        status = main()
    except (ValueError, OSError, MemoryError, OverflowError, subprocess.CalledProcessError) as error:
        print(f"failed, no comparison verdicts ({error})", file=sys.stderr)
        status = 3
    raise SystemExit(status)
