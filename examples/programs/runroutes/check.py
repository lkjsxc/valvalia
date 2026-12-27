"""Exercise real private HTTP connections against independent fixture answers."""
import argparse
import contextlib
import email.utils
import hashlib
import itertools
import json
import shutil
import urllib.parse
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
WORK = Path("target/runroutes").resolve()
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
TIMEOUT = 20
RUNS = {
    "r8": ("core", 8, "failure", {
        "log": b"abcZ!", "prefix": b"abc", "added": b"", "zero": b"",
        "café.bin": b"\0\xff\x80\n",
    }),
    "r7": ("core", 7, "success", {
        "log": b"abcY!", "prefix": b"ab", "removed": b"", "zero": b"",
        "café.bin": b"\0\xff\x80\n",
    }),
    "r1": ("tools", 1, "failure", {}),
    "r6": ("tools", 7, "success", {"log": b"older"}),
}
ORDER = sorted(RUNS, key=lambda key: (RUNS[key][1], key))
COUNT = 0


def fixture(root, runs):
    rows = []
    for key, (project, sequence, result, files) in runs.items():
        fields = [key, project, str(sequence), result]
        if files:
            (root / key).mkdir()
        for name, data in files.items():
            (root / key / name).write_bytes(data)
            fields.append(f"{name}:{len(data)}")
        rows.append("\t".join(fields))
    (root / "catalog.tsv").write_bytes(("\n".join(rows) + "\n").encode())


def contents(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def record(key):
    project, seq, result, files = RUNS[key]
    return dict(id=key, project=project, sequence=seq, result=result,
                artifacts=[dict(name=name, size=len(data)) for name, data in sorted(files.items())])


def listing(keys=ORDER, cursor=None):
    return dict(runs=[record(key) for key in keys], next=cursor)


def emit(folder, entry="main.vva"):
    h = hashlib.sha256(COMPILER.read_bytes())
    h.update(entry.encode())
    for source in sorted(folder.glob("*.vva")):
        h.update(source.name.encode() + b"\0" + source.read_bytes() + b"\0")
    ir = WORK / (h.hexdigest() + ".vvair")
    if not ir.exists():
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            output = Path(tmp) / "checked.vvair"
            subprocess.run([COMPILER, "ir", folder / entry, "--no-store", "-o", output],
                           check=True, timeout=55)
            output.replace(ir)
    return ir


def command(ir, engine, root):
    return [COMPILER, "run", ir, "--engine", engine, "--grant", "output",
            "--grant", f"root={root}", "--grant", "listener=127.0.0.1:0",
            "--grant", "clock", "--grant", "ready", "--grant", "stop", "--grant", "scratch"]


def startup(proc):
    data = b""
    deadline = time.monotonic() + TIMEOUT
    while data.count(b"\n") < 2:
        assert select.select([proc.stdout], [], [], max(0, deadline - time.monotonic()))[0], data
        chunk = os.read(proc.stdout.fileno(), 4096)
        assert chunk, data
        data += chunk
    match = re.fullmatch(rb"port ([0-9]+)\nstop-target ([0-9]+)\n", data)
    assert match, data
    port, target = map(int, match.groups())
    assert 0 < port < 65536 and target > 1 and os.getpgid(target) == proc.pid
    return port, target


@contextlib.contextmanager
def server(ir, engine, root):
    before = contents(root)
    with subprocess.Popen(command(ir, engine, root), stdout=subprocess.PIPE,
                          start_new_session=True) as proc:
        try:
            port, target = startup(proc)
            try:
                yield port
            finally:
                if proc.poll() is None and os.getpgid(target) == proc.pid:
                    os.kill(target, signal.SIGTERM)
                out, _ = proc.communicate(timeout=TIMEOUT)
                assert proc.returncode == 0 and re.fullmatch(rb"stopping [0-9]+\nstopped\n", out), out
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=TIMEOUT)
    assert contents(root) == before


def connect(port):
    return socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT)


def request(path, method="GET", close=False, data=b""):
    end = "close" if close else "keep-alive"
    return (f"{method} {path} HTTP/1.1\r\nHost: localhost\r\nConnection: {end}\r\n"
            f"Content-Length: {len(data)}\r\n\r\n").encode() + data


def response(stream, head=False):
    status = stream.readline(512)
    headers = {}
    while True:
        line = stream.readline(2048)
        if line == b"\r\n":
            break
        assert line.endswith(b"\r\n"), (status, line)
        name, value = line[:-2].decode("ascii").split(": ", 1)
        assert name not in headers, name
        headers[name] = value
    date = headers.pop("Date")
    assert email.utils.format_datetime(email.utils.parsedate_to_datetime(date), usegmt=True) == date
    assert re.fullmatch("[0-9]+", headers.pop("X-Elapsed-Nanoseconds"))
    length = int(headers["Content-Length"])
    assert 0 <= length <= 262144
    return status, headers, b"" if head else stream.read(length)


def expected(value, head=False, close=False):
    status = "200 OK"
    if isinstance(value, int):
        status = {400: "400 Bad Request", 404: "404 Not Found"}[value]
        kind = "text/plain; charset=utf-8"
        body = (status + "\n").encode()
    elif isinstance(value, bytes):
        body = value
        kind = "application/octet-stream"
    else:
        body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        kind = "application/json"
    headers = {"Content-Length": str(len(body)), "Content-Type": kind,
               "Connection": "close" if close else "keep-alive", "X-Content-Type-Options": "nosniff"}
    return f"HTTP/1.1 {status}\r\n".encode(), headers, b"" if head else body


def verify(got, want):
    global COUNT
    assert got == want, (got, want)
    COUNT += 1


def snapshots(port):
    with connect(port) as a, connect(port) as b, a.makefile("rb") as first, b.makefile("rb") as second:
        a.sendall(request("/runs"))
        b.sendall(request("/runs/missing") + request("/runs/r7", close=True))
        verify(response(second), expected(404))
        verify(response(first), expected(listing()))
        verify(response(second), expected(record("r7"), close=True))
        assert second.read(1) == b""
        a.sendall(request("/runs", "HEAD") + request("/runs/r8")
                  + request("/runs/r8", "HEAD") + request("/runs", close=True))
        verify(response(first, True), expected(listing(), head=True))
        verify(response(first), expected(record("r8")))
        verify(response(first, True), expected(record("r8"), head=True))
        verify(response(first), expected(listing(), close=True))
        assert first.read(1) == b""


def malformed(ir, engine, root):
    sample = b"r7\tcore\t7\tsuccess"
    cases = [
        (b"\xff\n", 0, "utf8"),
        (sample + b"\n" + sample + b"\n", 2, "duplicate-id"),
        (sample + b"\tlog:5\tlog:5\n", 1, "duplicate-name"),
        (sample + b"\t../log:5\n", 1, "basename"),
        (sample + b"\tlog:4\n", 1, "oversize"),
        (sample + b"\tlog:6\n", 1, "short"),
        (sample + b"\tlog:262144\n", 1, "budget"),
        (sample + b"\tmissing:0\n", 1, "open"),
        (sample.replace(b"7\tsuccess", b"-1\tsuccess") + b"\n", 1, "sequence"),
        (sample.replace(b"success", b"unknown") + b"\n", 1, "result"),
        (sample.replace(b"r7", b"latest") + b"\n", 1, "id"),
    ]
    fixture(root, RUNS)
    for data, row, op in cases:
        (root / "catalog.tsv").write_bytes(data)
        result = subprocess.run(command(ir, engine, root), timeout=TIMEOUT,
                                stdout=subprocess.PIPE, check=True)
        verify(result.stdout.split(b" subject=")[0], f"catalog error row={row} op={op}".encode())
        assert b"port " not in result.stdout


def flat(patterns, path):
    parts = path.split("/")
    candidates = []
    for index, pattern in patterns:
        pieces = pattern.split("/")
        if len(parts) != len(pieces) or not all(parts):
            continue
        captures = []
        for piece, part in zip(pieces, parts):
            if piece.startswith("{"):
                captures.append(f"{piece[1:-1]}={part}")
            elif part != piece:
                break
        else:
            rank = tuple(not piece.startswith("{") for piece in pieces)
            candidates.append((rank, " ".join([str(index), *captures])))
    return sorted(candidates)[-1][1] if candidates else "-"


def permutations(engine):
    patterns = ["runs/{key}", "runs/latest", "runs/{key}/artifacts/{file}",
                "runs/latest/report/{item}"]
    paths = ["runs/r7", "runs/latest", "runs/latest/artifacts/log",
             "runs/latest/report/log", "runs/r7/report/log", "runs/r8/artifacts/café",
             "runs", "other/r7", "runs/r8/", "runs//artifacts/name"]
    ir = emit(HERE, "route_probe.vva")
    result = subprocess.run([COMPILER, "run", ir, "--engine", engine, "--grant", "output"],
                            check=True, capture_output=True, timeout=TIMEOUT)
    lines = result.stdout.decode().splitlines()
    assert len(lines) == 240
    for order in itertools.permutations(enumerate(patterns)):
        for path in paths:
            verify(lines.pop(0), flat(order, path))


def authority(engine):
    ir = emit(HERE, "authority_probe.vva")
    result = subprocess.run([COMPILER, "run", ir, "--engine", engine, "--grant", "output"],
                            check=True, capture_output=True, timeout=TIMEOUT)
    verify(result.stdout, b"")
    source = (HERE / "authority_probe.vva").read_text()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        probe = Path(tmp) / "trace.vva"
        probe.write_text(source.replace("let _ = output;", 'output.write(b"trace");'))
        result = subprocess.run([COMPILER, "check", probe, "--no-store"],
                                capture_output=True, timeout=TIMEOUT)
        message = result.stderr.decode()
        assert result.returncode and ":11:1: E_AUTHORITY" in message, message
        assert "select -> trace" in message and " -> helper -> stdout_write" in message, message
        print(message.splitlines()[0], flush=True)
        verify(message.count("E_AUTHORITY"), 1)


def one_connection(port, cases):
    with connect(port) as client, client.makefile("rb") as stream:
        for i, (method, path, value) in enumerate(cases):
            close = i == len(cases) - 1
            client.sendall(request(path, method, close=close))
            head = method == "HEAD"
            verify(response(stream, head), expected(value, head, close))
        assert stream.read(1) == b""


def artifacts(port):
    latest = max((k for k in ORDER if RUNS[k][2] == "success"), key=lambda k: (RUNS[k][1], k))
    cases = [("GET", "/runs/latest", record(latest)),
             ("GET", "/%72uns/%6catest", record(latest)),
             ("GET", "/runs/r8", record("r8")),
             ("GET", "/runs/r8/artifacts/missing", 404),
             ("GET", "/runs/latest/artifacts/log", 404),
             ("GET", "/runs/r7/artifacts/%2e%2e", 400),
             ("GET", "/runs/r7%2fartifacts/log", 400),
             ("GET", "/runs/r7/artifacts/a%2Fb", 400),
             ("GET", "/runs/r7/artifacts/%252F", 400),
             ("GET", "/runs/r7/artifacts/log/more", 404),
             ("GET", "/runs/r7/artifacts/", 404),
             ("GET", "/runs/%72%37", record("r7"))]
    for key in ("r7", "r8", "r6"):
        for name, data in RUNS[key][3].items():
            path = f"/runs/{key}/artifacts/{urllib.parse.quote(name)}"
            cases.extend([("HEAD", path, data), ("GET", path, data)])
    one_connection(port, cases)


def precedence(port):
    with connect(port) as client, client.makefile("rb") as stream:
        client.sendall(request("/runs/latest") + request("/runs/r8", close=True))
        actual = [response(stream), response(stream)]
        assert stream.read(1) == b""
    wanted = [expected(record("r7")), expected(record("r8"), close=True)]
    return [(i, got, want) for i, (got, want) in enumerate(zip(actual, wanted)) if got != want]


def mutant(ir, engine, root):
    with server(ir, engine, root) as port:
        verify(precedence(port), [])
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        copy = Path(tmp)
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, copy / source.name)
        source = copy / "routes.vva"
        text = source.read_text()
        guard = "table.records[previous].specificity > table.records[candidate].specificity"
        assert text.count(guard) == 1
        source.write_text(text.replace(guard, "previous < candidate"))
        with server(emit(copy), engine, root) as port:
            differences = precedence(port)
            verify(differences, [(0, expected(404), expected(record("r7")))])
    print(f"{engine} latest=200/r7 first-match=404 r8=200/both", flush=True)


def run(engine, stage):
    WORK.mkdir(exist_ok=True, parents=True)
    ir = emit(HERE)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        malformed(ir, engine, Path(tmp))
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        root = Path(tmp)
        fixture(root, RUNS)
        assert contents(root) == contents(HERE / "fixture")
        with server(ir, engine, root) as port:
            snapshots(port)
            if stage >= 2:
                artifacts(port)
        if stage >= 2:
            permutations(engine)
            authority(engine)
            mutant(ir, engine, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 3))
    args = parser.parse_args()
    try:
        run(args.engine, args.through)
    except BaseException as error:
        print(f"{args.engine} expected=1..{args.through} completed=partial results={COUNT} failed {error!r}")
        raise
    print(f"{args.engine} expected=1..{args.through} completed=1..{args.through} results={COUNT} complete")
