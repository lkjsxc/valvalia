"""Independent HTTP clients for pinned ranges and restored subscriptions."""
from pathlib import Path
import shutil
import tempfile

import check_publish as pub
from check_cache import LOG
from check_feed import sample
from check_download import expected, get


def membership(c, engine):
    publisher = c.emit(c.HERE, function="publish")
    ir = c.emit(c.HERE, function="download")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        for n in range(1, 4):
            c.generation(root, n, sample(n))
        c.publish(root, 1)
        pub.install(c, publisher, engine, root, 1, 2)
        index = root/"PROJECTS"
        stale = index.read_bytes()
        pub.install(c, publisher, engine, root, 2, 3)
        c.verify((root/"HISTORY").read_bytes(), pub.history(3))
        c.mark("publish")
        shutil.rmtree(root/"g2")
        path = "/history?after=1&budget=4096"
        tools = path+"&projects=tools"
        prior = dict(generation=2, runs=2, records=None)
        full = dict(events=[prior, dict(generation=3, runs=1, records=[c.record("r7", sample(3))])], cursor=3)
        with c.server(ir, engine, root, download=True) as port:
            c.verify(get(c, port, LOG+"?generation=2", []), expected(3, b"", 404))
            c.mark("retired")
            c.fetch(port, tools, dict(events=[prior], cursor=3))
            c.fetch(port, path+"&projects=core", full)
            c.mark("filtered")
        valid = index.read_bytes()
        assert b"tools" in valid
        for data in (stale, valid[:-1], valid.replace(b"tools", b"pools")):
            index.write_bytes(data)
            with c.server(ir, engine, root, download=True) as port:
                c.verify(get(c, port, tools, []), expected(3, b"", 404))
                c.fetch(port, path, full)
        c.mark("damage")
        c.mark("unfiltered")
        index.unlink()
        with c.server(ir, engine, root, download=True) as port:
            c.fetch(port, path, full)
            c.verify(get(c, port, tools, []), expected(3, b"", 404))
        c.mark("legacy")


def variant(c, root, file, before, after):
    for path in c.HERE.glob("*.vva"):
        shutil.copy(path, root)
    path = root/file
    text = path.read_text()
    assert text.count(before) == 1, before
    path.write_text(text.replace(before, after))
    return root


def race(c, engine):
    import contextlib
    import http.client
    import check_cache as cache
    from check_feed import receive, frame

    archive = c.emit(c.HERE, function="cached_download")
    builds = {n: sample(n) for n in (1, 2, 3)}
    data = {n: bytes([n, 0, 255]) for n in builds}
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp, tempfile.TemporaryDirectory(dir=c.WORK) as scratch:
        root = Path(tmp)
        for n, runs in builds.items():
            c.generation(root, n, runs)
        (root/"HISTORY").write_bytes(pub.history(2))
        c.publish(root, 2)
        with cache.proxy() as listener, c.server(archive, engine, root, download=True,
                peer=listener.getsockname()[1]) as port, c.connect(port) as conn, conn.makefile("rb") as stream:
            conn.sendall(b"GET /events?subscriber=p HTTP/1.1\r\nHost: localhost\r\nLast-Event-ID: 1\r\n\r\n")
            c.verify([stream.readline(100) for _ in range(4)], [b"HTTP/1.1 200 OK\r\n", b"Connection: close\r\n",
                     b"Content-Type: text/event-stream\r\n", b"\r\n"])
            pin, event = receive(stream)
            c.verify((pin, event), (2, frame(2, builds)))
        c.mark("replay")
        copy = variant(c, Path(scratch), "dispatch.vva", "artifact(runs, &hit.captures)",
                       "artifact(&store.current.runs, &hit.captures)")
        mutant = c.emit(copy, function="cached_download")
        want = [expected(pin, data[pin], 206, (0, 2)), expected(3, data[3], 206, (0, 2)),
                expected(1, b"", 404), expected(3, b"", 409)]
        for ir in (archive, mutant):
            c.publish(root, pin)
            with cache.proxy() as listener, c.server(ir, engine, root, download=True,
                    peer=listener.getsockname()[1], publishing=True) as port, contextlib.ExitStack() as stack:
                # Hold all readers at the final CRLF. Publish while none can dispatch.
                readers = []
                for generation, cursor in [(pin, pin), (3, 3), (1, 1), (3, pin)]:
                    sock = stack.enter_context(c.connect(port))
                    sock.sendall((f"GET {LOG}?generation={generation} HTTP/1.1\r\nHost: localhost\r\n"
                                  f"Last-Event-ID: {cursor}\r\nRange: bytes=0-1\r\n").encode())
                    readers.append(sock)
                c.publish(root, 3)
                c.fetch(port, "/refresh", {"generation": 3}, "POST")
                for sock in readers:
                    sock.sendall(b"\r\n")
                actual = []
                for sock in readers:
                    with http.client.HTTPResponse(sock) as resp:
                        resp.begin()
                        actual.append((resp.status, dict(resp.getheaders()), resp.read()))
                for request, reply in [(cache.command(b"GET", b"3/r7/log"), cache.NULL),
                                       (cache.command(b"SET", b"3/r7/log", data[3]), b"-ERR full\r\n")]:
                    with listener.accept()[0] as peer:
                        peer.settimeout(c.TIMEOUT)
                        c.verify(cache.read_command(peer), request)
                        peer.sendall(reply)
                import time
                end = time.monotonic()+c.TIMEOUT
                counts = cache.stats(c, port)["cache"]
                while counts["pending"] and time.monotonic() < end:
                    time.sleep(.02)
                    counts = cache.stats(c, port)["cache"]
                c.verify((counts["bypass"], counts["pending"], counts["fills"]), (1, 0, 0))
                wrong = [i for i in range(4) if actual[i] != want[i]]
                c.verify(actual[1:], want[1:])
                if ir == archive:
                    c.verify(wrong, [])
                    c.mark("joined")
                    c.mark("bypass")
                else:
                    c.verify(wrong, [0])
                    c.verify(actual[0], (*want[0][:2], data[3][:2]))
                    print(engine, "pin 2 expected 0200, mutant 0300 with tag 2, control 0300 with tag 3")
                    c.mark("mutant")


def direct(c, engine):
    from check_download import tag
    ir = c.emit(c.HERE, function="download")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        c.generation(root, 1, sample(1))
        c.publish(root, 1)
        with c.server(ir, engine, root, download=True) as port:
            fields = [("rAnGe", "bytes=1-"), ("If-Range", tag(1)), ("If-None-Match", tag(2))]
            c.verify(get(c, port, LOG, fields, fragment=True), expected(1, bytes([1, 0, 255]), 206, (1, 3)))
            c.mark("borrowed")
            for key, value in fields:
                for extra in [value, "other"]:
                    duplicate = fields + [("X-End", "ignored"), (key.upper(), extra)]
                    c.verify(get(c, port, LOG, duplicate, fragment=True), expected(1, b"", 400))
            c.mark("duplicate")


def reconcile(c, engine):
    import subprocess
    import check_cache as cache
    from check_feed import replay

    def run(ir, extra):
        return subprocess.run([c.COMPILER, "run", ir, "--engine", engine, "--grant", "output", *extra],
                              capture_output=True, check=True, timeout=c.TIMEOUT).stdout

    pin = "8128fa4dc692bdbe6207865660bbb9dc401ce10e"
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        c.generation(root, 3, sample(3))
        c.publish(root, 3)
        (root/"HISTORY").write_bytes(pub.history(3))
        with c.server(c.emit(c.HERE), engine, root) as port:
            a, b = replay(c, port, 1, 3)
        rows = [a, a, a.replace(b'"runs":2', b'"runs":3'), a, b, a, b[:-1]]
        arguments = ["--grant", "args", "--", *(x for frame in rows for x in ("ci", frame)), "other", a]
        c.verify(run(c.emit(c.HERE, "reconcile.vva"), arguments),
                 b"new\nduplicate\nconflict\nduplicate\nadvanced\nstale\ninvalid\nnew\n")
        c.mark("publications")
        tar = root/"cache.tar"
        subprocess.run(["git", "archive", "-o", tar, pin, cache.PEER, "LICENSE", "NOTICE"],
                       check=True, timeout=c.TIMEOUT)
        subprocess.run(["tar", "-xf", tar, "-C", root], check=True, timeout=c.TIMEOUT)
        peer = root/cache.PEER
        for path in (c.HERE/"ledger.vva", c.HERE/"peer"/"receipts.vva"):
            assert not (peer/path.name).exists()
            shutil.copy(path, peer)
        c.verify((peer/"ledger.vva").read_bytes(), (c.HERE/"ledger.vva").read_bytes())
        c.mark("identical")
        want = bytearray()
        for key, reply, answer in [("x", 1, "new"), ("x", 1, "duplicate"), ("x", 2, "conflict"),
                                   ("y", 1, "conflict"), ("x", 1, "duplicate"), ("x", 2, "new"),
                                   ("x", 3, "advanced"), ("x", 1, "stale")]:
            for blob in (f"INCR {key}".encode(), f":{reply}".encode()):
                want.extend(len(blob).to_bytes(4, "big")+blob)
            want.extend((answer+"\n").encode())
        c.verify(run(c.emit(peer, "receipts.vva"), []), want)
        c.mark("receipts")


def closures(c, engine):
    import http.client
    from check_download import tag
    ir = c.emit(c.HERE, function="download")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        data = b"\xff\0fresh"
        runs = sample(2)
        runs["r7"][3]["log"] = data
        c.generation(root, 2, runs)
        c.publish(root, 2)
        with c.server(ir, engine, root, download=True) as port, c.connect(port) as a, c.connect(port) as b:
            for sock, version in [(a, 1), (b, 2)]:
                sock.sendall((f"GET {LOG} HTTP/1.1\r\nHost: localhost\r\nRange: bytes=1-3\r\n"
                              f"If-Range: {tag(version)}\r\n").encode())
            b.sendall(b"\r\n")
            a.sendall(b"\r\n")
            for sock, name, want in [(a, "stale", expected(2, data)), (b, "current", expected(2, data, 206, (1, 4)))]:
                with http.client.HTTPResponse(sock) as reply:
                    reply.begin()
                    c.verify((reply.status, dict(reply.getheaders()), reply.read()), want)
                c.mark(name)


def chunks(c, engine):
    import subprocess
    probe = c.emit(c.HERE, "sender_probe.vva")
    run = subprocess.run([c.COMPILER, "run", probe, "--engine", engine, "--grant", "output"],
                         check=True, capture_output=True, timeout=c.TIMEOUT)
    data = bytes(range(256))*5
    c.verify(run.stdout, b"1024\n"+data[3:1024]+b"3\n"+data[1024:1026]+b"1\n"+data[1026:1027]+b"23\n"+data[1027:1050])
    c.mark("short")
    ir = c.emit(c.HERE, function="download")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        rows = sample(1)
        rows["r7"][3].update(log=data, empty=b"")
        c.generation(root, 1, rows)
        c.publish(root, 1)
        with c.server(ir, engine, root, download=True) as port:
            c.verify(get(c, port, LOG, [("Range", "bytes=3-1049")]), expected(1, data, 206, (3, 1050)))
            c.mark("crossing")
            c.verify(get(c, port, LOG.replace("log", "empty"), [("Range", "bytes=0-")]),
                     expected(1, b"", 416, name="empty"))
            c.mark("empty")


def errors(c, engine):
    import select
    import check_cache as cache
    ir = c.emit(c.HERE, function="cached_download")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp, cache.proxy() as listener:
        root = Path(tmp)
        c.generation(root, 2, sample(2))
        c.publish(root, 2)
        with c.server(ir, engine, root, download=True, peer=listener.getsockname()[1]) as port:
            before = cache.stats(c, port)
            for path, fields in [(LOG, [("Range", "bytes=7-3")]), (LOG, [("Range", "bytes=1-")]*2),
                                 (LOG+"?generation=1", [("Range", "bytes=no")])]:
                c.verify(get(c, port, path, fields), expected(2, b"", 400))
            c.mark("syntax")
            c.verify(get(c, port, LOG+"?generation=1", [("Range", "bytes=0-")]), expected(1, b"", 404))
            c.mark("expired")
            c.verify(cache.stats(c, port), before)
            c.verify(select.select([listener], [], [], 0)[0], [])
            c.mark("untouched")


def threads(c, engine):
    import os
    import select
    import signal
    import subprocess
    import time
    ir = c.emit(c.HERE, function="plan")
    data = bytes(range(256))*400

    def reply(span):
        if span:
            start, end = span
            status = "206 Partial Content"
            interval = f"{start}-{end-1}"
            body = data[start:end]
        else:
            status, interval, body = "416 Range Not Satisfiable", "*", b""
        return (f"HTTP/1.1 {status}\r\nConnection: close\r\nX-Generation: 5\r\n"
                f"Content-Range: bytes {interval}/{len(data)}\r\nContent-Length: {len(body)}\r\n\r\n").encode()+body

    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        c.generation(root, 5, {"r7": ("core", 5, "success", {"log": data})})
        c.publish(root, 5)
        for width in (1, 2):
            peak = 1
            overlap = ("bytes=3000-", (3000, len(data)))
            cases = [overlap, ("bytes=-0", None)]
            # A complete plan can fit in one scheduling slice. If necessary,
            # observe up to six more of the same full overlapping plans.
            for i in range(8):
                if i >= len(cases) and (engine != "native" or peak >= width):
                    break
                right, span = cases[i] if i < len(cases) else overlap
                def compare(got, expected):
                    if i < len(cases):
                        c.verify(got, expected)
                    else:
                        assert got == expected, (got, expected)

                args = [c.COMPILER, "run", ir, "--entry", "plan", "--engine", engine,
                        "--grant", "output", "--grant", "args", "--grant", f"root={root}",
                        "--grant", f"threads={width}", "--", "r7", "log", "bytes=1-99999", right]
                with subprocess.Popen(args, stdout=subprocess.PIPE, start_new_session=True) as proc:
                    try:
                        assert select.select([proc.stdout], [], [], c.TIMEOUT)[0]
                        compare(os.read(proc.stdout.fileno(), 9), b"planning\n")
                        if engine == "native":
                            # Both plans write more than a pipe buffer. Until we
                            # drain it the CLI and its runtime child stay alive.
                            tasks = f"/proc/{proc.pid}/task"
                            children = Path(f"{tasks}/{proc.pid}/children").read_text().split()
                            paths = [f"/proc/{pid}/task" for pid in children] + [tasks]
                            until = time.monotonic()+2
                            while time.monotonic() < until and not select.select([proc.stdout], [], [], 0)[0]:
                                for path in paths:
                                    peak = max(peak, len(os.listdir(path)))
                            print(f"width={width} plan={i+1} peak_so_far={peak}", flush=True)
                        result = proc.communicate(timeout=c.TIMEOUT)[0]
                        compare(proc.returncode, 0)
                        want = reply((1, 100000))+reply(span)
                        assert result == want, (result[:150], len(result), len(want))
                    finally:
                        if proc.poll() is None:
                            os.killpg(proc.pid, signal.SIGKILL)
                            proc.wait(timeout=c.TIMEOUT)
            if engine == "native":
                print(f"threads={width} observed_tasks={peak}", flush=True)
                c.verify(peak, width)
            c.mark(f"width{width}")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        copy = variant(c, Path(tmp), "planner.vva", "3usize, right)", "3usize, left)")
        bad = subprocess.run([c.COMPILER, "check", copy/"main.vva", "--entry", "plan", "--no-store"],
                             timeout=120, capture_output=True)
        text = bad.stderr.decode()
        print(text[:500], flush=True)
        reason = "left.* conflicts with exclusive borrow held by $ (created at 32:37)"
        assert bad.returncode and text.splitlines()[0] == f"{copy}/planner.vva:32:70: E_BORROW {reason}", text
        assert all("E_BLOCKED" in line for line in text.splitlines()[1:])
        c.mark("overlap")


def seal(c, engine):
    import subprocess
    ir = c.emit(c.HERE, function="download")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        c.generation(root, 2, sample(2))
        c.publish(root, 2)
        with c.server(ir, engine, root, download=True) as port:
            c.verify(get(c, port, LOG+"?generation=2", []), expected(2, b"\x02\0\xff"))
            c.mark("allowed")
            c.verify(get(c, port, LOG+"?generation=1", []), expected(1, b"", 404))
            c.mark("expired")
        line = "let tag = selected.tag();"
        mistake = 'let fake = crate::selected::Selected { generation: selected.number(), validator: String::from("\\"1/r7/6c6f67\\"") }; let tag = fake.tag();'
        copy = variant(c, root, "ranges.vva", line, mistake)
        position = (copy/"ranges.vva").read_text().split(mistake)[0].count("\n")+1
        result = subprocess.run([c.COMPILER, "check", copy/"main.vva", "--entry", "download", "--no-store"],
                                capture_output=True, timeout=120)
        error = result.stderr.decode()
        print(error[:500], flush=True)
        reason = ("only the defining unit may access a sealed representation through a declared member "
                  "of selected::Selected in ranges::artifact")
        assert result.returncode and error.splitlines()[0] == f"{copy}/ranges.vva:{position}:16: E_SEAL {reason}"
        assert all("E_BLOCKED" in line for line in error.splitlines()[1:])
        c.mark("splice")


def contracts(c, engine):
    import subprocess
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        entry = root/"span_probe.vva"
        module = root/"span.vva"
        good = (c.HERE/entry.name).read_text()
        source = (c.HERE/module.name).read_text()

        def call(program, body):
            entry.write_text(program)
            module.write_text(body)
            result = subprocess.run([c.COMPILER, "run", entry, "--engine", engine, "--no-store"],
                                    capture_output=True, timeout=c.TIMEOUT)
            print(result.stderr.decode()[:500], flush=True)
            return result.returncode, result.stdout, result.stderr.decode()

        c.verify(call(good, source), (0, b"1\n", ""))
        c.mark("one")
        status, out, error = call(good.replace("7usize, 8usize", "8usize, 7usize"), source)
        reason = f"cannot prove precondition of `span::length`: arg0 <= arg1 (declared at {module}:1:1)"
        assert status == 1 and not out and error.splitlines()[0] == f"{entry}:4:5: E_CONTRACT {reason}"
        assert all("E_BLOCKED" in line for line in error.splitlines()[1:])
        c.mark("static")
        dynamic = good.replace("    span::", "    if false { return 0usize; }\n    span::")
        c.verify(call(dynamic, source), (0, b"1\n", ""))
        c.verify(call(dynamic.replace("7usize, 8usize", "8usize, 7usize"), source),
                 (1, b"", f"{module}:1: R0009 precondition failed\n"))
        c.mark("pre")
        c.verify(call(good, source.replace("    end - start", "    end - start + 1usize")),
                 (1, b"", f"{module}:2: R0010 postcondition failed\n"))
        c.mark("post")
        c.generation(root, 1, sample(1))
        c.publish(root, 1)
        with c.server(c.emit(c.HERE, function="download"), engine, root, download=True) as port:
            c.verify(get(c, port, LOG, [("Range", "bytes=2-1")]), expected(1, b"", 400))
            c.verify(get(c, port, LOG, [("Range", "bytes=1-1")]), expected(1, b"\x01\0\xff", 206, (1, 2)))
        c.mark("external")


def parts(c, port, data, value, spans, boundary="rr-parts"):
    import http.client
    import email.parser
    import email.policy
    from check_download import tag

    with c.connect(port) as conn:
        wire = (f"GET {LOG} HTTP/1.1\r\nHost: localhost\r\nAccept: multipart/byteranges\r\n"
                f"If-Range: {tag(1)}\r\nRange: bytes={value}\r\n\r\n").encode()
        for i in range(0, len(wire), 3):
            conn.sendall(wire[i:i+3])
        with http.client.HTTPResponse(conn) as reply:
            reply.begin()
            raw = b"".join(iter(lambda: reply.read(3), b""))
            typ = f"multipart/byteranges; boundary={boundary}"
            c.verify((reply.status, sorted(reply.getheaders()), conn.recv(1)), (206, sorted([
                ("Connection", "close"), ("Accept-Ranges", "bytes"), ("ETag", tag(1)),
                ("Content-Type", typ), ("Content-Length", str(len(raw)))]), b""))
    msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(
        f"Content-Type: {typ}\r\n\r\n".encode() + raw)
    assert not msg.defects and not msg.preamble and not msg.epilogue
    c.verify([(list(p.raw_items()), p.get_payload(decode=True), p.defects) for p in msg.iter_parts()],
             [([("Content-Type", "application/octet-stream"), ("Content-Range", f"bytes {a}-{b-1}/{len(data)}")],
               data[a:b], []) for a, b in spans])


def multipart(c, engine):
    from check_download import tag
    ir = c.emit(c.HERE, function="download")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
        root = Path(tmp)
        runs = sample(1)
        data = bytes(range(256))*32 + b"--rr-parts"
        runs["r7"][3]["log"] = data
        c.generation(root, 1, runs)
        c.publish(root, 1)
        with c.server(ir, engine, root, download=True) as port:
            def fetch(value, extra=()):
                return get(c, port, LOG, [("Accept", "multipart/byteranges"),
                            ("Range", "bytes="+value), *extra], fragment=True)

            parts(c, port, data, "1-256,13-13,0-0,-2", [(1, 257), (13, 14), (0, 1), (8200, 8202)])
            c.mark("parts")
            parts(c, port, data, "8202-,2-4", [(2, 5)])
            c.verify(fetch("1-2,4-5", [("If-Range", tag(2))]), expected(1, data))
            c.mark("mixed")
            c.verify(fetch("8202-,-0"), expected(1, data, 416))
            c.mark("unsatisfied")
            for value in ("1-2,", "0-0,3-2", "1-,,-1", "0-0,0-0,0-0,0-0,0-0"):
                c.verify(fetch(value), expected(1, data, 400))
            c.verify(get(c, port, LOG, [("Range", "bytes=0-0,1-1")]), expected(1, data, 400))
            c.mark("invalid")
            parts(c, port, data, "0-4095,4096-8191", [(0, 4096), (4096, 8192)])
            for value in ("0-4096,4096-8191", "0-0,-10"):
                c.verify(fetch(value), expected(1, data, 400))
            c.mark("limits")


def late_fill(c, engine, peer_ir):
    import contextlib
    import time
    import check_cache as cache
    from check_download import ack, subscriber, tag
    from check_feed import frame, receive

    archive = c.emit(c.HERE, function="cached_download")
    builds = {n: sample(n) for n in (1, 2, 3)}
    data = {n: bytes([n, 0, 255]) for n in builds}
    progress = "/drain?subscriber=slow"
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp, contextlib.ExitStack() as stack:
        root = Path(tmp)/"archive"
        store = Path(tmp)/"cache"
        root.mkdir()
        store.mkdir()
        for n, runs in builds.items():
            c.generation(root, n, runs)
        c.publish(root, 1)
        writer = stack.enter_context(cache.writer(c, peer_ir, engine, store))
        listener = stack.enter_context(cache.proxy())
        proxy = listener.getsockname()[1]

        def accept():
            sock = listener.accept()[0]
            sock.settimeout(c.TIMEOUT)
            return sock

        with c.server(archive, engine, root, publishing=True, download=True, peer=proxy) as port:
            slow = subscriber(c, stack, port, "slow")
            c.verify(receive(slow), (1, frame(1, builds)))
            c.verify(get(c, port, LOG, []), expected(1, data[1]))
            with accept() as conn:
                request = cache.read_command(conn)
                c.verify(request, cache.command(b"GET", b"1/r7/log"))
                result = cache.raw(c, writer, request)
                c.verify(result, cache.NULL)
                conn.sendall(result)
            held = stack.enter_context(accept())
            delayed = cache.read_command(held)
            c.verify(delayed, cache.command(b"SET", b"1/r7/log", data[1]))
            c.verify(cache.stats(c, port)["cache"]["pending"], 1)
            c.mark("hold")
            for n in (2, 3):
                (root/"HISTORY").write_bytes(pub.history(n))
                c.publish(root, n)
                c.fetch(port, "/refresh", dict(generation=n), "POST")
                c.fetch(port, progress, dict(cursor=1, waiting=True, latest=n, next="replay", view=n==2))
            counts = cache.stats(c, port)
            c.verify((counts["abandoned_fills"], counts["cache"]["pending"], counts["cache"]["fills"]), (1, 0, 0))
            c.verify(held.recv(1), b"")
            c.mark("swaps")

        with c.server(archive, engine, root, download=True, peer=proxy) as port, c.connect(port) as stream, stream.makefile("rb") as source:
            stream.sendall(b"GET /events?subscriber=slow HTTP/1.1\r\nHost: localhost\r\nLast-Event-ID: 1\r\n\r\n")
            c.verify([source.readline(128) for _ in range(4)], [b"HTTP/1.1 200 OK\r\n", b"Connection: close\r\n",
                      b"Content-Type: text/event-stream\r\n", b"\r\n"])
            for n in (2, 3):
                c.verify(receive(source), (n, frame(n, builds)))
            waiting = dict(cursor=3, waiting=True, latest=3, next="current", view=True)
            c.fetch(port, progress, waiting)
            c.mark("restart")
            c.verify(cache.raw(c, writer, delayed), b"+OK\r\n")
            old = cache.raw(c, writer, cache.command(b"GET", b"1/r7/log"))
            c.verify(old, cache.bulk(data[1]))
            key = cache.command(b"GET", b"3/r7/log")
            c.verify(cache.raw(c, writer, key), cache.NULL)
            c.verify(get(c, port, LOG+"?generation=1", []), expected(1, b"", 404))
            c.fetch(port, progress, waiting)
            c.mark("obsolete")
            for validator, answer in [(1, expected(3, data[3])), (3, expected(3, data[3], 206, (0, 2)))]:
                headers = [("Last-Event-ID", "3"), ("Range", "bytes=0-1"), ("If-Range", tag(validator))]
                c.verify(get(c, port, LOG, headers), answer)
                with accept() as conn:
                    c.verify(cache.read_command(conn), key)
                    conn.sendall(old)
                deadline = time.monotonic()+c.TIMEOUT
                while (stats := cache.stats(c, port)["cache"])["pending"]:
                    assert time.monotonic() < deadline
                    time.sleep(.02)
                c.verify((stats["conflicts"], stats["served"], stats["hits"]), (1 if validator == 1 else 2, 0, 0))
                c.fetch(port, progress, waiting)
            c.mark("conflict")
            ack(c, port, "slow", 3)
            c.fetch(port, progress, dict(waiting, waiting=False))
            c.mark("current")


def phases(c, engine):
    import select
    import time
    import check_cache as cache

    archive = c.emit(c.HERE, function="cached_download")
    data = b"\x01\0\xff"
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp, cache.proxy() as listener:
        root = Path(tmp)
        for n in (1, 2):
            c.generation(root, n, sample(n))
        c.publish(root, 1)
        with c.server(archive, engine, root, publishing=True, download=True,
                      peer=listener.getsockname()[1]) as port:
            for mode in ("missing", "verified", "cancelled"):
                c.verify(get(c, port, LOG, []), expected(1, data))
                for i, (request, reply) in enumerate(cache.fill(b"1/r7/log", data)):
                    with listener.accept()[0] as conn:
                        conn.settimeout(c.TIMEOUT)
                        c.verify(cache.read_command(conn), request)
                        if i == 2 and mode == "cancelled":
                            c.publish(root, 2)
                            c.fetch(port, "/refresh", dict(generation=2), "POST")
                            c.verify(conn.recv(1), b"")
                        else:
                            conn.sendall(cache.NULL if i == 2 and mode == "missing" else reply)
                end = time.monotonic()+c.TIMEOUT
                while (counts := cache.stats(c, port))["cache"]["pending"]:
                    assert time.monotonic() < end and not select.select([listener], [], [], .02)[0]
                stats = counts["cache"]
                c.verify((stats["failed"], stats["hits"], stats["served"], stats["cancelled"],
                          counts["abandoned_fills"]), (1, int(mode != "missing"), int(mode == "cancelled"),
                                                       int(mode == "cancelled"), 0))
                c.mark(mode)
