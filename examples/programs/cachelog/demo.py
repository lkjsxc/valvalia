"""Exercise the pinned client and retry, rotation and live replication in disposable roots."""
import argparse
from pathlib import Path
import tempfile

from continuous import at, polling
from rotate import budget
from check import STREAM, u64, Suite, client, replicated, request, same, manifest, OK, status
from compare import cas
from receipts import packet
from touches import notice, subscribe
from two_replicas import observed


def demo(suite):
    leader = replicated(suite)
    follower = replicated(suite)
    budget(leader, 5, 20000)
    polling(follower)
    retry = (b"ONCE", b"demo", b"1", b"INCR", b"n")
    sample = manifest({b"absent": None, b"binary": b"\0\r\n\xff", b"empty": b"", b"n": b"7"})
    with suite.server(leader) as port:
        same(suite.invoke(port, "restore", data=sample), b"")
        same(suite.invoke(port, "capture", "binary", "empty", "n", "absent"), sample)
        with client(port) as writer:
            writer.ask(b":8\r\n", *retry)
            writer.ask(b":8\r\n", *retry)
            status(writer, 0, 4)
        suite.passed(f"writer port={port} restored 3 keys, INCR n=8")
        with suite.follow(follower, port) as rp, client(rp) as reader:
            at(reader, 4)
            reader.get(b"n", b"8")
            reader.get(b"absent", None)
            reader.get(b"empty", b"")
            reader.get(b"binary", b"\0\r\n\xff")
            reader.ask(b"-ERR readonly\r\n", b"DEL", b"n")
            suite.passed(f"follower port={rp} cursor=4 n=8")
    with suite.server(leader) as port, client(port) as writer:
        writer.get(b"n", b"8")
        writer.ask(b":9\r\n", b"INCR", b"n")
        writer.ask(b":10\r\n", b"INCR", b"n")
        status(writer, 5, 6)
        writer.ask(b":8\r\n", *retry)
        writer.get(b"n", b"10")
        suite.passed(f"writer port={port} checkpoint=5 last=6")
        with suite.follow(follower, port) as rp, client(rp) as reader:
            at(reader, 6)
            reader.get(b"n", b"10")
            reader.get(b"binary", b"\0\r\n\xff")
            writer.ask(b":11\r\n", b"ONCE", b"demo", b"2", b"INCR", b"n")
            at(reader, 7)
            reader.get(b"n", b"11")
            suite.passed(f"follower port={rp} caught up to cursor=7 n=11")

        pair = request(*cas(1, (0, b"INCR", b"x"), (0, b"INCR", b"y")))
        with client(port) as notices, client(port) as lost:
            subscribe(notices, 7, 1)
            lost.send(b"FENCE", b"2", pair)
            notices.expect(notice(8, b"x", b"y"))
        writer.ask(OK, b"CHECKPOINT")
        suite.passed("lost acknowledgment after notice 8, checkpointed x and y")
    with suite.server(leader) as port, client(port) as writer, client(port) as stale:
        writer.ask(b"-ERR generation\r\n", b"FENCE", b"2", pair)
        writer.ask(b"*2\r\n:1\r\n:1\r\n", b"FENCE", b"3", pair)
        subscribe(stale, 7, 1)
        stale.expect(b"-ERR gap 8\r\n")
        with suite.follow(follower, port) as rp, client(rp) as reader:
            at(reader, 8)
            for conn in (writer, reader):
                saved = packet(pair, b"*2\r\n:1\r\n:1\r\n")
                conn.ask(request(b"8", saved), b"RECEIPT", u64(STREAM), b"cas")
                conn.ask(observed(8, b"1", b"1"), b"OBSERVE", b"x", b"y")
            suite.passed("generation 3 replayed both ones, follower recovered at cursor 8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    suite = None
    with tempfile.TemporaryDirectory(dir="target", prefix="cachelog-demo-") as work:
        try:
            suite = Suite(args.engine, Path(work))
            suite.follower = suite.emit(Path(__file__).with_name("follower.vva"), "follower")
            demo(suite)
        except Exception as error:
            n = suite.count if suite else 0
            print(f"expected=6 completed={n} results={n} failed {error}")
            raise
        print(f"expected=6 completed={suite.count} results={suite.count} complete")


if __name__ == "__main__":
    main()
