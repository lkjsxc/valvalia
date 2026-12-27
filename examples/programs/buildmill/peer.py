"""Private, pinned integration using Run Routes' own server lifecycle."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tarfile

REV = "2dc2691fa6bdb336d4bcff0d06c314d5a1592292"


def load(root):
    peer = root / "peer"
    peer.mkdir()
    code = "examples/programs/runroutes"
    archive = peer / "fixture.tar"
    subprocess.run(["git", "archive", "-o", archive, REV, code, "LICENSE", "NOTICE"],
                   check=True, timeout=20)
    with tarfile.open(archive) as bundle:
        bundle.extractall(peer, filter="data")
    folder = peer / code
    spec = importlib.util.spec_from_file_location("runroutes_check", folder / "check.py")
    routes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(routes)
    return routes, folder


def verify(root, engine, archive, expected, emit):
    routes, folder = load(root)
    ir = emit(folder / "main.vva", folder)

    def record(i, files):
        return dict(id=f"r{i}", project="mill", sequence=i,
                    result="failure" if i == 3 else "success",
                    artifacts=[dict(name=k, size=len(v)) for k, v in sorted(files.items())])

    records = [record(i, files) for i, files in enumerate(expected, 1)]
    with routes.server(ir, engine, archive) as port:
        def fetch(path, method="GET", body=b"", size=None):
            with routes.connect(port) as sock, sock.makefile("rb") as stream:
                sock.sendall(routes.request(path, method, True, body))
                status, headers, data = routes.response(stream, method == "HEAD")
                assert status == b"HTTP/1.1 200 OK\r\n" and stream.read(1) == b""
                if size is not None:
                    assert int(headers["Content-Length"]) == size
                return data

        assert json.loads(fetch("/runs/latest")) == records[1]
        assert json.loads(fetch("/runs")) == dict(runs=records, next=None)
        for name in ("zero", "blob"):
            data = expected[1][name]
            path = "/runs/r2/artifacts/" + name
            assert fetch(path, size=len(data)) == data
            assert fetch(path, "HEAD", size=len(data)) == b""
        a, b, _ = expected
        differences = []
        for name in sorted(a.keys() | b.keys()):
            before, after = a.get(name), b.get(name)
            first = None
            if before is None:
                change = "added"
            elif after is None:
                change = "removed"
            elif before == after:
                change = "unchanged"
            else:
                change = "modified"
                first = next((i for i, (x, y) in enumerate(zip(before, after)) if x != y),
                             min(len(before), len(after)))
            differences.append(dict(name=name, change=change, first=first,
                                    before=None if before is None else len(before),
                                    after=None if after is None else len(after)))
        diff = json.loads(fetch("/compare", "POST", b"left=r1&right=r2"))
        assert diff == dict(left="r1", right="r2", artifacts=differences), diff
    print("Run Routes", REV, "latest list GET/HEAD empty binary compare drain complete")
