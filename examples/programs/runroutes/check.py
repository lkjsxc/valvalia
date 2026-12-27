"""Exercise real private HTTP connections against independent fixture answers."""
import argparse
import contextlib
import email.utils
import hashlib
import http.client
import itertools
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import socket
import subprocess
import tempfile
import sys
import time
import urllib.parse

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


def record(key, runs=RUNS):
    project, seq, result, files = runs[key]
    return dict(id=key, project=project, sequence=seq, result=result,
                artifacts=[dict(name=name, size=len(data)) for name, data in sorted(files.items())])


def listing(keys=ORDER, cursor=None):
    return dict(runs=[record(key) for key in keys], next=cursor)


def emit(folder, entry="main.vva", function="main"):
    h = hashlib.sha256(COMPILER.read_bytes())
    h.update(os.fsencode((folder / entry).resolve()))
    if function != "main":
        h.update(b"\0" + function.encode())
    sources = sorted(folder.glob("*.vva"))
    if entry in ("authority_probe.vva", "matcher_probe.vva", "selector_probe.vva"):
        sources = [folder / entry]
    elif entry == "client_probe.vva":
        sources = [folder / entry, folder / "resp.vva"]
    elif entry == "route_probe.vva":
        sources = [folder / file for file in (entry, "routes.vva", "segments.vva", "names.vva")]
    for source in sources:
        h.update(source.name.encode() + b"\0" + source.read_bytes() + b"\0")
    ir = WORK / (h.hexdigest() + ".vvair")
    if not ir.exists():
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            output = Path(tmp) / "checked.vvair"
            extra = ["--entry", function] if function != "main" else []
            subprocess.run([COMPILER, "ir", folder / entry, "--no-store", "-o", output, *extra],
                           check=True, timeout=120)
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
def server(ir, engine, root, *, publishing=False, peer=None, width=1, download=False):
    before = contents(root)
    args = command(ir, engine, root) + ["--grant", f"threads={width}"]
    if download:
        args = command(ir, engine, root)[:-2] + ["--entry", "download" if peer is None else "cached_download"]
        if peer is not None:
            args.extend(["--grant", f"peer=127.0.0.1:{peer}", "--grant", "timer"])
    elif peer is not None:
        args.extend(["--entry", "cached", "--grant", f"peer=127.0.0.1:{peer}", "--grant", "timer"])
    with subprocess.Popen(args, stdout=subprocess.PIPE,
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
    if not publishing:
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
    if "Allow" not in headers:
        assert re.fullmatch("[0-9]+", headers.pop("X-Elapsed-Nanoseconds"))
    length = int(headers["Content-Length"])
    assert 0 <= length <= 262144
    return status, headers, b"" if head else stream.read(length)


def expected(value, head=False, close=False):
    status = "200 OK"
    if isinstance(value, tuple):
        status = "405 Method Not Allowed"
        kind = "text/plain; charset=utf-8"
        body = (status + "\n").encode()
    elif isinstance(value, int):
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
    if isinstance(value, tuple):
        headers["Allow"] = value[0]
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


def rejected(ir, engine, root, row, op):
    before = contents(root)
    with subprocess.Popen(command(ir, engine, root), stdout=subprocess.PIPE,
                          start_new_session=True) as proc:
        try:
            out, _ = proc.communicate(timeout=TIMEOUT)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=TIMEOUT)
    assert proc.returncode == 0 and b"port " not in out and len(out.splitlines()) == 1, out
    verify(out.split(b" subject=")[0], f"catalog error row={row} op={op}".encode())
    assert contents(root) == before


def byte_limit(ir, engine):
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        root = Path(tmp)
        overhead = len(b"big\ttests\t1\tsuccess\tdata:000000\n")
        count = 262144 - overhead
        data = (bytes(range(256)) * 1024)[:count]
        fixture(root, {"big": ("tests", 1, "success", {"data": data})})
        manifest = root / "catalog.tsv"
        assert manifest.stat().st_size + count == 262144
        with server(ir, engine, root) as port:
            one_connection(port, [("GET", "/runs/big/artifacts/data", data)])
        manifest.write_bytes(manifest.read_bytes().replace(str(count).encode(), str(count + 1).encode()))
        (root / "big" / "data").write_bytes(data + b"!")
        rejected(ir, engine, root, 1, "budget")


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
        rejected(ir, engine, root, row, op)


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


def page(project=None, result=None, limit=32, after=None, offset=0):
    selected = [k for k in ORDER if (not project or RUNS[k][0] == project)
                and (not result or RUNS[k][2] == result)]
    if after:
        selected = [k for k in selected if (RUNS[k][1], k) > after]
    selected = selected[offset:]
    keys = selected[:limit]
    cursor = None
    if len(selected) > len(keys):
        key = keys[-1]
        cursor = f"{RUNS[key][1]}.{key}"
    return listing(keys, cursor)


def filters(port):
    cases = []
    for project in [None, "core", "tools", "none"]:
        for result in [None, "failure", "success"]:
            where = {k: v for k, v in dict(project=project, result=result).items() if v}
            query = urllib.parse.urlencode(where)
            cases.append(("GET", "/runs?" + query, page(**where)))
    for limit in [1, 2, 3, 32]:
        cursor = None
        while True:
            query = f"limit={limit}"
            after = None
            if cursor:
                query += f"&after={cursor}"
                seq, key = cursor.split(".")
                after = int(seq), key
            answer = page(limit=limit, after=after)
            cases.append(("GET", "/runs?" + query, answer))
            cursor = answer["next"]
            if not cursor:
                break
    cases.extend([
        ("GET", "/runs?offset=4", page(offset=4)),
        ("GET", "/runs?after=8.r8", page(after=(8, "r8"))),
        ("GET", "/runs?%70roject=%63ore&result=success", page("core", "success")),
        ("GET", "/runs?result=success&limit=1&after=7.r6", page(result="success", after=(7, "r6"))),
        ("HEAD", "/runs?offset=1&limit=2", page(offset=1, limit=2)),
        ("GET", "/runs/r8?limit=1", 400),
    ])
    for bad in ["offset=5", "project=core&offset=3", "offset=-1", "offset=01",
                "offset=18446744073709551616", "limit=0", "limit=33", "limit=+1",
                "limit=1&limit=2", "limit=1&%6cimit=2", "project=core&project=core",
                "after=1.r7", "after=7.r6&offset=1", "project=core&after=7.r6",
                "after=7", "after=7.", "result=oops", "result=", "project=%ff",
                "project=%", "project=%QZ", "project=%2f", "project=%2563ore",
                "extra=x", "result", "&", "limit=1&", "x=" + "a" * 511]:
        cases.append(("GET", "/runs?" + bad, 400))
    one_connection(port, cases)


def comparison(left, right):
    a, b = RUNS[left][3], RUNS[right][3]
    changes = []
    for name in sorted(a.keys() | b.keys()):
        first = None
        if name not in a:
            status = "added"
        elif name not in b:
            status = "removed"
        elif a[name] == b[name]:
            status = "unchanged"
        else:
            status = "modified"
            pairs = itertools.zip_longest(a[name], b[name])
            first = next(i for i, (x, y) in enumerate(pairs) if x != y)
        changes.append(dict(name=name, change=status,
                            before=len(a[name]) if name in a else None,
                            after=len(b[name]) if name in b else None, first=first))
    return dict(left=left, right=right, artifacts=changes)


def preflight(port, path, size, method="POST"):
    with connect(port) as client, client.makefile("rb") as stream:
        header = request(path, method).replace(b"Length: 0", f"Length: {size}".encode())
        client.sendall(header)
        verify(response(stream), expected(400, close=True))
        assert stream.read(1) == b""


def comparisons(port):
    pairs = [(f"left={left}&right={right}".encode(), comparison(left, right))
             for left, right in itertools.product(ORDER, repeat=2)]
    boundary = b"left=" + b"l" * 32 + b"&right=" + b"r" * 32
    assert len(boundary) == 76
    pairs.append((boundary, 404))
    pairs += [(b"right=r8&left=r%37", comparison("r7", "r8")),
              (b"left=r8&right=unknown", 404), (b"left=unknown&right=r7", 404)]
    for bad in [b"left=r7", b"left=r7&right=r8&right=r8", b"left=r7&right=",
                b"left=r7&right=latest", b"left=r7&right=../x", b"left=r7&right=%ff",
                b"left=\xff&right=r8", b"left=r7&right=r8&extra=0", b""]:
        pairs.append((bad, 400))
    with connect(port) as client, client.makefile("rb") as stream:
        for body, answer in pairs:
            client.sendall(request("/compare", "POST", data=body))
            verify(response(stream), expected(answer))
        client.sendall(request("/runs/latest", close=True))
        verify(response(stream), expected(record("r7"), close=True))
        assert stream.read(1) == b""
    preflight(port, "/compare", 77)
    preflight(port, "/compare?limit=1", 5)
    preflight(port, "/runs", 1, "GET")


def batch(keys):
    return dict(items=[dict(id=k, run=record(k) if k in RUNS else None) for k in keys])


def batches(port):
    keys = ["r8", "absent", "r7"]
    value = batch(keys)
    size = len(expected(value)[2])
    ids = b"ids=r8,absent,r7"
    many = [f"x{i}" for i in range(16)]
    longest = [str(i) + "x" * 30 for i in range(16)]
    body = ("ids=" + ",".join(longest)).encode()
    longest[-1] = longest[-1][:len(longest[-1]) - (len(body) - 512)]
    body = ("ids=" + ",".join(longest)).encode()
    assert len(body) == 512
    cases = [(body, batch(longest)), (ids, value), (ids + f"&budget={size}".encode(), value),
             (ids + f"&budget={size-1}".encode(), 400),
             (b"ids=r7%2Cr8", batch(["r7", "r8"])),
             (("ids=" + ",".join(many)).encode(), batch(many)),
             (("ids=" + ",".join(many + ["last"])).encode(), 400)]
    for bad in [b"ids=r8,r8", b"ids=r7,", b"ids=,x", b"ids=latest", b"ids=../r8",
                b"ids=r8&budget=4097", b"ids=r8&budget=1", b"ids=r7&budget=0",
                b"ids=r7&ids=r8", b"ids=r7&foo=1", b"ids=", b""]:
        cases.append((bad, 400))
    with connect(port) as client, client.makefile("rb") as stream:
        for body, answer in cases:
            client.sendall(request("/batch", "POST", data=body))
            verify(response(stream), expected(answer))
        client.sendall(request("/runs/r7", close=True))
        verify(response(stream), expected(record("r7"), close=True))
        assert stream.read(1) == b""
    preflight(port, "/batch", 513)


def methods(port):
    reads, writes = ("GET, HEAD",), ("POST",)
    one_connection(port, [
        ("POST", "/runs", reads),
        ("DELETE", "/runs/latest", reads),
        ("OPTIONS", "/runs/r8", reads),
        ("PATCH", "/runs/r8/artifacts/log", reads),
        ("GET", "/batch", writes),
        ("HEAD", "/batch", writes),
        ("GET", "/compare", writes),
        ("HEAD", "/compare", writes),
        ("PUT", "/%63ompare", writes),
        ("PUT", "/unknown", 404),
        ("HEAD", "/runs/missing", 404),
        ("HEAD", "/runs?limit=-1", 400),
        ("GET", "/runs/latest", record("r7")),
    ])
    with connect(port) as client, client.makefile("rb") as stream:
        client.sendall(request("/runs/r7", "POST", data=b"x")[:-1])
        verify(response(stream), expected(reads, close=True))
        assert stream.read(1) == b""


def pause(port):
    # Force a pause after a partial start line and again in the body. Another
    # connection must complete while the first client is withholding bytes.
    with connect(port) as slow, slow.makefile("rb") as pending:
        slow.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        data = request("/compare", "POST", data=b"left=r8&right=r7")
        slow.sendall(data[:5])
        one_connection(port, [("GET", "/runs/r1", record("r1"))])
        for chunk in [data[5:16], data[16:25], data[25:-5]]:
            slow.sendall(chunk)
        one_connection(port, [("GET", "/runs?project=tools", page(project="tools"))])
        assert not select.select([slow], [], [], 0)[0]
        slow.sendall(data[-5:] + request("/runs/latest", "HEAD") + request("/runs/r8", close=True))
        verify(response(pending), expected(comparison("r8", "r7")))
        verify(response(pending, True), expected(record("r7"), head=True))
        verify(response(pending), expected(record("r8"), close=True))
        assert pending.read(1) == b""


def pipeline(port):
    sequence = [
        ("GET", "/runs/r7/artifacts/log", b"", b"abcY!"),
        ("POST", "/compare", b"left=r7&right=r8", comparison("r7", "r8")),
        ("HEAD", "/runs/r8/artifacts/log", b"", b"abcZ!"),
        ("GET", "/runs/r8/artifacts/caf%C3%A9.bin", b"", RUNS["r8"][3]["café.bin"]),
        ("HEAD", "/compare", b"", ("POST",)),
        ("POST", "/batch", b"ids=r8,r1", batch(["r8", "r1"])),
        ("GET", "/runs?after=7.r6&limit=1", b"", page(after=(7, "r6"), limit=1)),
        ("GET", "/runs/r7/artifacts/zero", b"", b""),
        ("HEAD", "/runs/latest", b"", record("r7")),
        ("GET", "/runs/nope", b"", 404),
    ] * 3
    with connect(port) as client, client.makefile("rb") as stream:
        frames, wants = [], []
        for i, (method, path, body, answer) in enumerate(sequence):
            close = i == len(sequence) - 1
            frames.append(request(path, method, close, body))
            wants.append(expected(answer, method == "HEAD", close))
        wire = b"".join(frames)
        for start in range(0, len(wire), 37):
            client.sendall(wire[start:start + 37])
        for (method, *_), want in zip(sequence, wants):
            verify(response(stream, method == "HEAD"), want)
        assert stream.read(1) == b""


def idle_stop(ir, engine, root):
    with contextlib.ExitStack() as stack:
        with server(ir, engine, root) as port:
            idle = stack.enter_context(connect(port))
            stream = stack.enter_context(idle.makefile("rb"))
            idle.sendall(request("/runs/r8"))
            verify(response(stream), expected(record("r8")))
            assert not select.select([idle], [], [], 0)[0]
        verify(stream.read(1), b"")


def limits(ir, engine):
    # Exercise both count limits, the first excluded row and a name whose
    # path resolves to a non-regular file. No large files are needed.
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        root = Path(tmp)
        runs = {f"s{i}": ("tests", i, "failure", {}) for i in range(32)}
        files = {f"item{i:02}": b"" for i in range(16)}
        runs["s0"] = ("tests", 0, "failure", files)
        fixture(root, runs)
        sample = dict(id="s0", project="tests", sequence=0, result="failure",
                      artifacts=[dict(name=k, size=0) for k in files])
        with server(ir, engine, root) as port:
            one_connection(port, [("GET", "/runs/latest", 404), ("GET", "/runs/s0", sample),
                                  ("GET", "/runs?offset=32", listing([])),
                                  ("GET", "/runs/s0/artifacts/item15", b"")])
        manifest = root / "catalog.tsv"
        for n in (33, 64):
            manifest.write_bytes(manifest.read_bytes() + b"".join(
                f"s{i}\ttests\t{i}\tfailure\n".encode() for i in range(len(runs), n)))
            runs.update({f"s{i}": ("tests", i, "failure", {}) for i in range(len(runs), n)})
            with server(ir, engine, root) as port:
                one_connection(port, [("GET", f"/runs/s{n-1}", dict(id=f"s{n-1}", project="tests",
                                       sequence=n-1, result="failure", artifacts=[]))])
        original = manifest.read_bytes()
        for data, row, op in [
            (original + b"s64\ttests\t64\tfailure\n", 65, "run-count"),
            (original.replace(b"item15:0", b"item15:0\tmore:0"), 1, "file-count"),
            (original.replace(b"item15:0", b"folder:0"), 1, "open"),
        ]:
            (root / "s0" / "folder").mkdir(exist_ok=True)
            manifest.write_bytes(data)
            rejected(ir, engine, root, row, op)


def publish(root, number):
    temp = root / "next"
    temp.write_bytes(f"{number}\n".encode())
    temp.replace(root / "CURRENT")


def generation(root, number, runs):
    folder = root / f"g{number}"
    folder.mkdir()
    (folder / "generation").write_bytes(f"{number}\n".encode())
    fixture(folder, runs)
    return folder


def fetch(port, path, answer, method="GET", body=b""):
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT)) as client:
        client.request(method, path, body)
        reply = client.getresponse()
        status, headers, data = expected(answer, method == "HEAD")
        verify((reply.status, reply.getheader("Content-Length"), reply.getheader("Allow"), reply.read()),
               (int(status.split()[1]), headers["Content-Length"], headers.get("Allow"), data))


def reloads(ir, engine):
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        root = Path(tmp)
        for n in range(1, 7):
            runs = {f"r{i}": ("core", n, "success", {"log": f"{n}/{i}".encode()}) for i in range(33)}
            generation(root, n, runs)
        (root / "g2/r32/log").unlink()
        (root / "g3/r32/log").write_bytes(b"3")
        (root / "g4/generation").write_bytes(b"5\n")
        publish(root, 1)
        with server(ir, engine, root, publishing=True) as port:
            fetch(port, "/generation", {"generation": 1})
            for bad in [2, 3, 4, 7, "01", "../g5"]:
                publish(root, bad)
                fetch(port, "/refresh", 400, "POST")
                fetch(port, "/runs/r32/artifacts/log", b"1/32")
            publish(root, 5)
            fetch(port, "/prepare", {"generation": 5}, "POST")
            publish(root, 6)
            fetch(port, "/runs/r7/artifacts/log", b"1/7")
            fetch(port, "/commit", 400, "POST")
            fetch(port, "/generation", {"generation": 1})
            fetch(port, "/refresh", {"generation": 6}, "POST")
            for i in range(33):
                fetch(port, f"/runs/r{i}/artifacts/log", f"6/{i}".encode())
            publish(root, 5)
            fetch(port, "/refresh", 400, "POST")
            fetch(port, "/generation", {"generation": 6})
            fetch(port, "/refresh", ("POST",))
            preflight(port, "/refresh", 1)


def matcher_control(engine):
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        # Keep the Unix socket path within the host limit.
        path = Path(tmp) / "s"
        ir = emit(HERE, "matcher_probe.vva")
        with socket.socket(socket.AF_UNIX) as peer:
            peer.bind(str(path))
            peer.listen(1)
            peer.settimeout(TIMEOUT)
            result = subprocess.run([COMPILER, "run", ir, "--engine", engine, "--grant",
                                     f"cache=unix:{path}"], timeout=TIMEOUT, check=True)
            with peer.accept()[0] as conn:
                conn.settimeout(TIMEOUT)
                verify(conn.recv(1), b"")
        probe = Path(tmp) / "write.vva"
        source = (HERE / "matcher_probe.vva").read_text()
        probe.write_text(source.replace("let _ = cache;", 'let _ = cache.write(b"SET");'))
        result = subprocess.run([COMPILER, "check", probe, "--no-store"],
                                capture_output=True, timeout=TIMEOUT)
        diagnostic = result.stderr.decode()
        assert result.returncode and "E_AUTHORITY" in diagnostic, diagnostic
        assert ":4:5: E_AUTHORITY" in diagnostic and "accepts" in diagnostic, diagnostic
        assert " -> fill -> " in diagnostic and " -> file_write" in diagnostic, diagnostic
        print(diagnostic.splitlines()[0], flush=True)
        verify(diagnostic.count("E_AUTHORITY"), 2)


def retained(ir, engine):
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        root = Path(tmp)
        old = dict(RUNS)
        old["r6"] = ("core", 7, "success", {"log": b"older"})
        old["r9"] = ("core", 9, "success", {"log": b"z" * 65536})
        new = dict(old, a=("core", 1, "success", {}),
                   r7=("core", 7, "success", {"log": b"new"}),
                   r9=("core", 9, "success", {"log": b"!"}))
        for n, data in enumerate([old, new, RUNS], 1):
            generation(root, n, data)
        publish(root, 1)
        with server(ir, engine, root, publishing=True) as port:
            query = "/runs?project=core&result=success&limit=1"
            keys = sorted((k for k in old if old[k][0] == "core" and old[k][2] == "success"),
                          key=lambda k: (old[k][1], k))
            chain = []
            for i, key in enumerate(keys):
                cursor = f"1.core.success.{old[key][1]}.{key}" if i+1 < len(keys) else None
                chain.append(dict(runs=[record(key, old)], next=cursor))
            fetch(port, query, chain[0])
            with connect(port) as slow, slow.makefile("rb") as stream:
                slow.sendall(request("/runs/r9/artifacts/log"))
                assert stream.peek(1).startswith(b"H")
                publish(root, 2)
                fetch(port, "/refresh", {"generation": 2}, "POST")
                fetch(port, query, dict(runs=[record("a", new)], next="2.core.success.1.a"))
                for previous, answer in zip(chain, chain[1:]):
                    fetch(port, query + "&after=" + previous["next"], answer)
                first = chain[0]["next"]
                for bad in ["", "project=core&", "result=success&", "project=tools&result=success&"]:
                    fetch(port, f"/runs?{bad}after={first}", 400)
                fetch(port, "/compare?generation=1", comparison("r7", "r8"),
                      "POST", b"left=r7&right=r8")
                fetch(port, "/batch?generation=1", batch(["r7", "r8"]), "POST", b"ids=r7,r8")
                fetch(port, "/runs/r7/artifacts/log?generation=1", b"abcY!")
                fetch(port, "/runs/r7/artifacts/log", b"new")
                publish(root, 3)
                fetch(port, "/refresh", {"generation": 3}, "POST")
                fetch(port, query + "&after=" + first, 404)
                fetch(port, "/compare?generation=1", 404, "POST", b"left=r7&right=r8")
                fetch(port, "/runs/r7/artifacts/log?generation=2", b"new")
                verify(response(stream), expected(old["r9"][3]["log"]))


def event_frame(n, count, kind="build"):
    return (f'id: {n}\nevent: {kind}\ndata: {{"generation":{n},"runs":{count}}}\n\n').encode()


def read_event(stream, expected_frame):
    # Bound every read independently of transport segmentation.
    data = bytearray()
    while not data.endswith(b"\n\n"):
        part = stream.read(1)
        assert part and len(data) < 256, data
        data.extend(part)
    verify(bytes(data), expected_frame)


def subscribe(stack, port, since=None):
    client = stack.enter_context(connect(port))
    stream = stack.enter_context(client.makefile("rb"))
    header = "" if since is None else f"Last-Event-ID: {since}\r\n"
    wire = f"GET /events HTTP/1.1\r\nHost: localhost\r\n{header}\r\n".encode()
    for start in range(0, len(wire), 5):
        client.sendall(wire[start:start+5])
    verify(stream.readline(128), b"HTTP/1.1 200 OK\r\n")
    headers = {}
    for _ in range(10):
        line = stream.readline(256)
        if line == b"\r\n":
            break
        name, value = line.rstrip().split(b": ", 1)
        headers[name.lower()] = value
    verify((headers[b"content-type"], headers[b"connection"], b"content-length" in headers),
           (b"text/event-stream", b"close", False))
    return stream


def events(ir, engine):
    with tempfile.TemporaryDirectory(dir=WORK) as tmp, contextlib.ExitStack() as stack:
        root = Path(tmp)
        for n in [1, 2, 3, 4, 12]:
            generation(root, n, {f"r{i}": ("core", i, "success", {}) for i in range(n)})
        publish(root, 1)
        with server(ir, engine, root, publishing=True) as port:
            with contextlib.ExitStack() as first:
                live = subscribe(first, port)
                read_event(live, event_frame(1, 1))
                publish(root, 2)
                publish(root, 3)
                fetch(port, "/refresh", {"generation": 3}, "POST")
                read_event(live, event_frame(2, 2))
            replay = subscribe(stack, port, 2)
            read_event(replay, event_frame(3, 3))
            current = subscribe(stack, port, 3)
            read_event(current, b": current\n\n")
            one_connection(port, [("HEAD", "/generation", {"generation": 3}),
                                  ("GET", "/generation", {"generation": 3}),
                                  ("HEAD", "/events", ("GET",))])
            publish(root, 4)
            fetch(port, "/prepare", {"generation": 4}, "POST")
            fetch(port, "/commit", {"generation": 4}, "POST")
            for stream in [replay, current]:
                read_event(stream, event_frame(4, 4))
            publish(root, 12)
            fetch(port, "/refresh", {"generation": 12}, "POST")
            stale = subscribe(stack, port, 1)
            for stream in [replay, current, stale]:
                read_event(stream, event_frame(12, 12, "reset"))
        for stream in [replay, current, stale]:
            verify(stream.read(1), b"")


def delta(before, after, filters):
    def selected(rows):
        return {k: v for k, v in rows.items()
                if ("project" not in filters or v[0] == filters["project"])
                and ("result" not in filters or v[2] == filters["result"])}
    a, b = selected(before), selected(after)
    rows = []
    for key in sorted(a.keys() | b.keys()):
        if a.get(key) != b.get(key):
            kind = "added" if key not in a else "removed" if key not in b else "modified"
            rows.append(dict(id=key, change=kind))
    return rows


def exports(ir, engine):
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        root = Path(tmp)
        old = dict(RUNS)
        new = dict(old, a=("core", 5, "success", {}), z=("tools", 8, "failure", {}),
                   r7=("core", 7, "success", dict(old["r7"][3], log=b"abcX!")),
                   r6=("tools", 7, "failure", old["r6"][3]))
        del new["r1"]
        generation(root, 1, old)
        generation(root, 2, new)
        long_project = "x"*32
        third = dict(old, b=(long_project, 1, "success", {}), c=(long_project, 1, "success", {}))
        generation(root, 3, third)
        publish(root, 1)
        with server(ir, engine, root, publishing=True) as port:
            publish(root, 2)
            fetch(port, "/refresh", {"generation": 2}, "POST")
            base = "/changes?from=1&to=2"
            for filters in [{}, {"project": "tools"}, {"result": "success"}, {"project": "none"}]:
                rows = delta(old, new, filters)
                prefix = "1.2.{}.{}.".format(filters.get("project", ""), filters.get("result", ""))
                url = base + "".join(f"&{k}={v}" for k, v in filters.items())
                cursor = ""
                remaining = rows[:]
                while True:
                    path = url + ("&after="+cursor if cursor else "")
                    size = 76
                    fits = []
                    for n in range(1, len(remaining)+1):
                        next_id = prefix+remaining[n-1]["id"] if n < len(remaining) else None
                        value = dict(changes=remaining[:n], next=next_id)
                        if len(expected(value)[2]) <= size:
                            fits.append(value)
                    answer = fits[-1] if remaining else dict(changes=[], next=None)
                    fetch(port, f"{path}&budget={size}", answer)
                    remaining = remaining[len(answer["changes"]):]
                    cursor = answer["next"]
                    if not cursor:
                        assert not remaining
                        break
            rows = delta(old, new, {})
            first = dict(changes=rows[:1], next="1.2...a")
            limit = len(expected(first)[2])
            fetch(port, f"{base}&budget={limit}", first)
            fetch(port, f"{base}&budget={limit-1}", 400)
            fetch(port, base+"&budget=4096", dict(changes=rows, next=None), "HEAD")
            for suffix in ["", "&budget=0", "&budget=4097", "&budget=80&after=2.1...a",
                           "&budget=80&project=core&after=1.2...a", "&budget=80&after=1.2...r8"]:
                fetch(port, base+suffix, 400)
            fetch(port, base+"&budget=1", 400)
            fetch(port, "/changes?from=2&to=1&budget=4096",
                  dict(changes=delta(new, old, {}), next=None))
            fetch(port, base+"&budget=4096&after=1.2...a", dict(changes=rows[1:], next=None))
            publish(root, 3)
            fetch(port, "/refresh", {"generation": 3}, "POST")
            fetch(port, base+"&budget=76&after=1.2...a", 404)
            # The final page fits even when a single change plus its cursor does not.
            filters = {"project": long_project, "result": "success"}
            both = dict(changes=delta(new, third, filters), next=None)
            limit = len(expected(both)[2])
            one = dict(changes=both["changes"][:1], next=f"2.3.{long_project}.success.b")
            assert len(expected(one)[2]) > limit
            url = f"/changes?from=2&to=3&project={long_project}&result=success"
            fetch(port, f"{url}&budget={limit}", both)
            fetch(port, f"{url}&budget={limit-1}", 400)


def three_builds(runs, base, left, right):
    stores = [runs[k][3] for k in (base, left, right)]
    items = []
    for name in sorted(set().union(*stores)):
        a, b, d = [s.get(name) for s in stores]
        if a == b == d:
            change = "unchanged"
        elif b == d:
            change = "both"
        elif a == b:
            change = "right"
        elif a == d:
            change = "left"
        else:
            change = "conflict"
        sizes = [len(x) if x is not None else None for x in (a, b, d)]
        items.append(dict(name=name, change=change, base=sizes[0], left=sizes[1], right=sizes[2]))
    return dict(base=base, left=left, right=right, artifacts=items)


def triples(ir, engine):
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        root = Path(tmp)
        sets = [
            {"same": b"\x00", "gone": b"", "prefix": b"a", "line": b"a\r\n",
             "equal_size": b"a", "empty": b""},
            {"same": b"\x00", "prefix": b"ab", "line": b"a\r\n",
             "equal_size": b"b", "added": b"", "empty": b""},
            {"same": b"\x00", "prefix": b"ab", "line": b"a\n",
             "equal_size": b"c", "added": b""},
        ]
        runs = {key: ("core", n, "success", files) for n, (key, files)
                in enumerate(zip(["base", "left", "right"], sets))}
        for i in range(3):
            runs[f"full{i}"] = ("core", i, "success", {f"a{i}_{j}": b"" for j in range(16)})
        boundary = ("a"*32, "b"*32, "d"*32)
        for key in boundary:
            runs[key] = ("core", 1, "success", {})
        generation(root, 1, runs)
        newer = dict(runs, right=("core", 2, "success", sets[1]))
        generation(root, 2, newer)
        for width in [1, 2]:
            publish(root, 1)
            with server(ir, engine, root, publishing=True, width=width) as port:
                cases = list(itertools.permutations(["base", "left", "right"]))
                cases.extend([("base", "base", "base"), ("full0", "full1", "full2")])
                for a, b, d in cases:
                    body = f"base={a}&left={b}&right={d}".encode()
                    fetch(port, "/triple?generation=1", three_builds(runs, a, b, d), "POST", body)
                body = b"base="+b"a"*32+b"&left="+b"b"*32+b"&right="+b"d"*32
                assert len(body) == 114
                fetch(port, "/triple", three_builds(runs, *boundary), "POST", body)
                fetch(port, "/triple", 404, "POST", b"base=x&left=base&right=left")
                preflight(port, "/triple", 115)
                for bad in [b"base=base&right=right", b"base=base&left=left&right=left&right=right",
                            b"base=latest&right=right&left=left", b"base=a&right=a&left=\xff"]:
                    fetch(port, "/triple", 400, "POST", bad)
                fetch(port, "/triple", ("POST",), "HEAD")
                publish(root, 2)
                fetch(port, "/refresh", {"generation": 2}, "POST")
                body = b"base=base&left=left&right=right"
                ids = ("base", "left", "right")
                fetch(port, "/triple?generation=1", three_builds(runs, *ids), "POST", body)
                fetch(port, "/triple", three_builds(newer, *ids), "POST", body)


# The old driver had no case names. Keep its result ordinals within each
# checkpoint, with explicit names for the three selected permutation cases.
# Later revisions added the 76-byte comparison to 3 and the 33- and 64-row
# acceptances to 4. Count their actual owners at the inherited tip.
OLD_TOTALS = (0, 18, 296, 384, 467, 522, 542, 569, 584, 602, 638, 667, 705,
              903, 966, 1025, 1043, 1061, 1183, 1209, 1239, 1327, 1536, 1547, 1559, 1670)
SAMPLE = {35: "runs/r7", 40: "runs/r8/artifacts/café", 44: "runs//artifacts/name"}
EXTRA = {26: ("selection", "omission", "inventory")}
EXTRA[27] = ('publish', 'retired', 'filtered', 'damage', 'unfiltered', 'legacy')
EXTRA[28] = ('replay', 'joined', 'bypass', 'mutant')
EXTRA[29] = ('borrowed', 'duplicate')
EXTRA[30] = ('publications', 'identical', 'receipts')
EXTRA[31] = ('stale', 'current')
EXTRA[32] = ('short', 'crossing', 'empty')
EXTRA[33] = ('syntax', 'expired', 'untouched')
EXTRA[34] = ('width1', 'width2', 'overlap')
EXTRA[35] = ('allowed', 'expired', 'splice')
EXTRA[36] = ('one', 'static', 'pre', 'post', 'external')
EXTRA[37] = ('parts', 'mixed', 'unsatisfied', 'invalid', 'limits')
EXTRA[38] = ('hold', 'swaps', 'restart', 'obsolete', 'conflict', 'current')
EXTRA[39] = ('missing', 'verified', 'cancelled')


def identity(stage, number):
    if stage == 2 and number in SAMPLE:
        return "0123/" + SAMPLE[number]
    if stage in EXTRA:
        return f"{stage}/{EXTRA[stage][number-1]}"
    return f"{stage}/{number}"


def inventory(stage):
    length = len(EXTRA[stage]) if stage in EXTRA else OLD_TOTALS[stage] - OLD_TOTALS[stage-1]
    return {identity(stage, i+1) for i in range(length)}


SMOKE = {"0123/" + path for path in SAMPLE.values()}


def selected(stages, focused):
    return set().union(*(inventory(stage) for stage in stages)) | (SMOKE if focused else set())


def account(want, got):
    if set(got) != want or len(got) != len(want):
        raise AssertionError((sorted(want-set(got)), sorted(set(got)-want), len(got)))


def selection():
    want = SMOKE | {"26/selection", "26/omission", "26/inventory"}
    verify(selected([26], True), want)
    try:
        account(want, want - {"0123/runs/r7"})
    except AssertionError as error:
        verify(error.args[0], (["0123/runs/r7"], [], 5))
    else:
        raise AssertionError("omission accepted")
    all_ids = selected(range(1, max(EXTRA)+1), False)
    old = {identity(n, i) for n in range(1, 26)
           for i in range(1, OLD_TOTALS[n]-OLD_TOTALS[n-1]+1)}
    assert len(old) == 1670 and SMOKE <= old
    verify(all_ids, old | {f"{n}/{name}" for n, names in EXTRA.items() for name in names})


def smoke(engine):
    patterns = ["runs/{key}", "runs/latest", "runs/{key}/artifacts/{file}",
                "runs/latest/report/{item}"]
    ir = emit(HERE, "route_probe.vva", "smoke")
    result = subprocess.run([COMPILER, "run", ir, "--entry", "smoke", "--engine", engine,
                             "--grant", "output"], check=True, capture_output=True, timeout=TIMEOUT)
    for path, line in zip(SAMPLE.values(), result.stdout.decode().splitlines(), strict=True):
        verify(line, flat(list(enumerate(patterns)), path))
        DONE.append("0123/" + path)


def checkpoint(c, engine, stage, writer):
    import check_cache
    import check_client
    import check_feed
    import check_publish
    import check_download
    import check_deploy

    if stage == 27:
        import check_resume
        return check_resume.membership(c, engine)
    if stage == 28:
        import check_resume
        return check_resume.race(c, engine)
    if stage == 29:
        import check_resume
        return check_resume.direct(c, engine)
    if stage == 30:
        import check_resume
        return check_resume.reconcile(c, engine)
    if stage == 31:
        import check_resume
        return check_resume.closures(c, engine)
    if stage == 32:
        import check_resume
        return check_resume.chunks(c, engine)
    if stage == 33:
        import check_resume
        return check_resume.errors(c, engine)
    if stage == 34:
        import check_resume
        return check_resume.threads(c, engine)
    if stage == 35:
        import check_resume
        return check_resume.seal(c, engine)
    if stage == 36:
        import check_resume
        return check_resume.contracts(c, engine)
    if stage == 37:
        import check_resume
        return check_resume.multipart(c, engine)
    if stage == 38:
        import check_resume
        return check_resume.late_fill(c, engine, writer())
    if stage == 39:
        import check_resume
        return check_resume.phases(c, engine)
    if stage == 26:
        return selection()
    if stage == 8:
        return check_client.check(c, engine)
    if stage in (9, 10, 13, 22, 24, 25):
        peer = writer()
    if stage in (9, 10, 13, 22):
        archive = emit(HERE, function="cached")
        if stage == 9:
            return check_cache.check(c, engine, archive, peer)
        if stage == 10:
            return check_cache.resilience(c, engine, archive, peer)
        if stage == 22:
            return check_deploy.deployment(c, engine, archive, peer)
        return check_feed.rollover(c, engine, emit(HERE), archive, peer)
    if stage in (20, 21, 23):
        test = {20: check_download.ranges, 21: check_download.drain, 23: check_download.resume}[stage]
        return test(c, engine, emit(HERE, function="download"))
    if stage in (24, 25):
        test = check_download.partial if stage == 24 else check_download.pressure
        return test(c, engine, emit(HERE, function="cached_download"), peer)

    ir = emit(HERE)
    if stage <= 4:
        if stage == 1:
            with tempfile.TemporaryDirectory(dir=WORK) as tmp:
                malformed(ir, engine, Path(tmp))
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            root = Path(tmp)
            fixture(root, RUNS)
            assert contents(root) == contents(HERE / "fixture")
            with server(ir, engine, root) as port:
                for test in {1: [snapshots], 2: [artifacts], 3: [filters, comparisons],
                             4: [batches, methods, pause, pipeline]}[stage]:
                    test(port)
            if stage == 2:
                permutations(engine)
                authority(engine)
                mutant(ir, engine, root)
            if stage == 4:
                idle_stop(ir, engine, root)
                limits(ir, engine)
                byte_limit(ir, engine)
    elif stage in (5, 6, 7, 11, 12):
        if stage == 6:
            matcher_control(engine)
        {5: reloads, 6: retained, 7: events, 11: exports, 12: triples}[stage](ir, engine)
    else:
        test = {14: check_feed.classify, 15: check_feed.pages, 16: check_feed.subscriptions,
                17: check_feed.review, 18: check_publish.check, 19: check_publish.race}[stage]
        test(c, engine, ir)


DONE = []


def mark(name):
    # Called only after the complete named group, including its assertions.
    DONE.append(f"{ACTIVE}/{name}")


def run(engine, stages, focused):
    import functools
    import check_cache
    WORK.mkdir(exist_ok=True, parents=True)
    c = sys.modules[__name__]
    writer = functools.cache(lambda: check_cache.writer_ir(c))
    if focused and 2 not in stages:
        smoke(engine)
    global ACTIVE
    for n in stages:
        ACTIVE = n
        start = len(DONE)
        before = COUNT
        checkpoint(c, engine, n, writer)
        if n > 26:
            assert COUNT > before
            account(inventory(n), DONE[start:])
            continue
        ids = [identity(n, i+1) for i in range(COUNT-before)]
        account(inventory(n), ids)
        DONE.extend(ids)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    group = parser.add_mutually_exclusive_group(required=True)
    for flag in ("--through", "--stage"):
        group.add_argument(flag, type=int, choices=range(1, max(EXTRA)+1))
    args = parser.parse_args()
    stages = [args.stage] if args.stage else range(1, args.through+1)
    want = selected(stages, bool(args.stage))
    scope = f"{args.stage}+sample" if args.stage else f"1..{args.through}"
    try:
        run(args.engine, stages, bool(args.stage))
        account(want, DONE)
    except BaseException as error:
        print(f"{args.engine} expected={scope} completed={len(DONE)}/{len(want)} results={COUNT} failed {error!r}")
        raise
    print(f"{args.engine} expected={scope} completed={scope} results={COUNT} complete")
