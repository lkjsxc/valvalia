"""Restart the publisher's readers and the unmodified cache independently."""
import contextlib
import http.client
import json
from pathlib import Path
import tempfile

import check_cache as cache
import check_feed as feed
import check_publish as publication


def manifest(c, port, n, runs):
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=c.TIMEOUT)) as client:
        client.request("GET", f"/index?generation={n}")
        reply = client.getresponse()
        body = reply.read()
        expected = dict(generation=n, runs=[c.record(k, runs) for k in sorted(runs, key=lambda k: (runs[k][1], k))])
        c.verify((reply.status, int(reply.getheader("Content-Length")), body),
                 (200, feed.size(expected), c.expected(expected)[2]))
        return json.loads(body)


def rebuild(c, port, n, runs):
    index = manifest(c, port, n, runs)
    files = {}
    for record in index["runs"]:
        for file in record["artifacts"]:
            key = record["id"] + "/" + file["name"]
            path = f'/runs/{record["id"]}/artifacts/{file["name"]}?generation={n}'
            with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=c.TIMEOUT)) as conn:
                conn.request("GET", path)
                reply = conn.getresponse()
                data = reply.read()
                want = runs[record["id"]][3][file["name"]]
                c.verify((reply.status, len(data), data), (200, file["size"], want))
                files[key] = data
    return index, files


def deployment(c, engine, archive, peer):
    publisher = c.emit(c.HERE, function="publish")
    with tempfile.TemporaryDirectory(dir=c.WORK) as tmp, cache.proxy() as listener:
        root, store = Path(tmp)/"archive", Path(tmp)/"cache"
        root.mkdir()
        store.mkdir()
        model = feed.History()
        for n in range(1, 20):
            c.generation(root, n, feed.sample(n))
        c.publish(root, 1)
        cursors = [1, 1, 1]
        clients = [None]*3
        resets = [0]*3
        with contextlib.ExitStack() as resources:
            writer = resources.enter_context(contextlib.ExitStack())
            reader = resources.enter_context(contextlib.ExitStack())
            upstream = writer.enter_context(cache.writer(c, peer, engine, store))
            def start():
                return reader.enter_context(c.server(archive, engine, root, publishing=True,
                                                      peer=listener.getsockname()[1]))
            port = start()
            for n in range(1, 20):
                runs = feed.sample(n)
                model.publish(n, runs)
                if n > 1:
                    publication.install(c, publisher, engine, root, n-1, n)
                    c.fetch(port, "/refresh", dict(generation=n), "POST")
                if n == 7:
                    writer.close()
                    c.fetch(port, "/generation", {"generation": n})
                    upstream = writer.enter_context(cache.writer(c, peer, engine, store))
                    c.verify(cache.raw(c, upstream, cache.command(b"GET", b"6/r7/log")),
                             cache.bulk(model.artifact(6)))
                if n == 13:
                    reader.close()
                    port = start()
                    c.fetch(port, "/index?generation=12", 404)
                for i, interval in enumerate((1, 9, 18)):
                    if (n-1) % interval:
                        continue
                    if n > 1:
                        replay = feed.replay(c, port, cursors[i], n)
                        c.verify(replay, model.after(cursors[i]))
                        if b"event: reset\n" in replay[0]:
                            resets[i] += 1
                            clients[i] = None
                    clients[i] = rebuild(c, port, n, runs)
                    cursors[i] = n
                    wire, counts = cache.drain(c, listener, port, upstream)
                    key = f"{n}/r7/log".encode()
                    want = cache.fill(key, model.artifact(n)) if i == 0 else [
                        (cache.command(b"GET", key), cache.bulk(model.artifact(n)))]
                    c.verify(wire, want)
                    c.verify((counts["failed"], counts["pending"], counts["conflicts"]), (0, 0, 0))
            c.verify(resets, [0, 2, 1])
            c.verify(cursors, [19]*3)
            for index, files in clients:
                c.verify(index, clients[0][0])
                c.verify(files, {str(path.relative_to(root/"g19")): path.read_bytes()
                                 for path in (root/"g19").glob("*/*")})
            c.verify(cache.raw(c, upstream, cache.command(b"STATUS")), cache.bulk(b"0 19 19"))
