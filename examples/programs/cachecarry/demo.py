"""Three disposable instances of the pinned server, one running at a time."""
import argparse
import socket
from fixture import HERE, HOST, OK, TIMEOUT, expect, gets, pack, prepare, replies, request, same, unpack


def seed(port, values):
    with socket.create_connection((HOST, port), TIMEOUT) as sock:
        for key, value in values.items():
            sock.sendall(request(b"SET", key, value))
            expect(sock, OK)


def demo(f):
    keys = [b"a", b"b", b"c"]
    original = {b"b": b"", b"c": b"\0\r\n\xff"}
    rows = [(key, original.get(key)) for key in keys]
    with f.real() as source:
        seed(source, original)
        data = f.invoke(source, ["capture", "c", "a", "b"], client=HERE / "main.vva")
        same(unpack(data), rows)
        same(data, pack(rows))
        print("capture", data.hex(), flush=True)
    with f.real() as other:
        seed(other, {b"a": b"", b"c": b"four"})
        diff = f.invoke(other, ["compare"], data)
        same(diff, b"added 0 - 0 61\nremoved 1 0 - 62\nchanged 2 4 4 63\n")
        print(diff.decode(), end="", flush=True)
    with f.real() as target:
        same(f.invoke(target, ["restore"], data), b"")
        with socket.create_connection((HOST, target), TIMEOUT) as sock:
            sock.sendall(gets(keys))
            expect(sock, replies(keys, original))
        same(f.invoke(target, ["compare"], data), b"")
        print("restore", replies(keys, original), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    with prepare(parser.parse_args().engine) as fixture:
        demo(fixture)
