"""Hold the append barrier until a concurrent read has been submitted."""
from concurrent.futures import ThreadPoolExecutor
import time

from check import (OK, TIMEOUT, client, multi, read_resp, replicated, request,
                   run, same, status)
from continuous import at, polling
from mill import SPEC, build, index, reference
from receipts import once_frame


def publication(suite):
    builder = suite.work / "buildmill.vvair"
    uploader = suite.work / "upload.vvair"
    src, work = suite.fresh(), suite.fresh()
    leader, follower = replicated(suite), replicated(suite)
    polling(follower)
    right = b"right\0"
    (src / "right").write_bytes(right)
    (src / "nothing").write_bytes(b"")

    def produce(seq, data):
        (src / "left").write_bytes(data)
        files = reference(data, right)
        build(suite, builder, src, work, seq, files)
        rows = {b"app/" + k: v for k, v in sorted(files.items())}
        rows[b"@app"] = index(seq, files)
        return rows

    def publish(seq, port):
        return run(*suite.command(uploader), "--grant", "args", "--grant", f"root={work}",
                   "--grant", f"peer=127.0.0.1:{port}", "--grant", "clock", "--grant", "ready",
                   "--grant", "threads=2", "--grant", "out", "--grant", "status",
                   "--", "app", str(seq))

    def frame(seq, rows):
        ops = [request(b"SET", k, v, str(seq-1).encode()) for k, v in rows.items()]
        raw = request(b"ONCE", b"@app", str(seq).encode(), b"CAS", *ops)
        return once_frame(seq, raw, b"*4\r\n" + OK * 4)

    old = produce(1, b"left1")
    keys = list(old) + [b"app/missing"]
    with suite.server(leader, suite.cut_writer) as port, client(port) as c:
        same(publish(1, port), old[b"@app"])
        same((leader / "tail").read_bytes(), frame(1, old))
        with suite.follow(follower, port) as rp, client(rp) as reader:
            at(reader, 1)
            reader.ask(multi(old, keys), b"MGET", *keys)
            (src / "left").unlink()
            result = run(*suite.command(builder), "--grant", f"src={src}", "--grant", f"work={work}",
                         "--grant", "input", "--grant", "out", data=SPEC)
            same(result.startswith(b"error "), True)
            same((work / "current").read_bytes(), b"\1")
            same(publish(1, port), old[b"@app"])
            status(c, 0, 1)
            new = produce(2, b"left2")
            gate = leader / "before-tail"
            gate.touch()
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(publish, 2, port)
                try:
                    end = time.monotonic() + min(TIMEOUT, 12)
                    marker = leader / "reached"
                    while not marker.exists() or marker.read_bytes() != b"before-tail":
                        if future.done():
                            raise AssertionError(future.result())
                        if time.monotonic() > end:
                            raise TimeoutError("publication barrier")
                        time.sleep(.01)
                    c.send(b"MGET", *keys)
                    reader.ask(multi(old, keys), b"MGET", *keys)
                finally:
                    gate.unlink()
                same(future.result(TIMEOUT), new[b"@app"])
                same(read_resp(c.reader), multi(new, keys))
            at(reader, 2)
            reader.ask(multi(new, keys), b"MGET", *keys)
        same((leader / "tail").read_bytes(), frame(1, old) + frame(2, new))
        c.ask(OK, b"CHECKPOINT")
    with suite.server(leader) as port, suite.follow(follower, port) as rp, client(rp) as reader:
        same(publish(2, port), new[b"@app"])
        status(reader, 2, 2)
        reader.ask(multi(new, keys), b"MGET", *keys)
    suite.passed("23.publish", "pinned mill failure, atomic replacement during reads, exact receipts and follower restart")
