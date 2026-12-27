from check import HERE, OK, STREAM, bulk, client, frame, replicated, run, same, u64


def watchers(suite):
    bits = bytes(int(stream == owner and key.startswith(b"k"))
                 for stream in [7, 8, 7] for key in [b"", b"k\0", b"other"] for owner in [7, 8])
    same(run(*suite.command(HERE / "watch_test.vva"), "--grant", "out"), bits)
    for stream in [STREAM, STREAM+1]:
        root = replicated(suite)
        (root / "stream").write_bytes(u64(stream))
        with suite.server(root) as port, client(port) as c, client(port) as w:
            w.ask(OK, b"WATCH", u64(stream), b"0", b"2", b"k")
            c.ask(b"-ERR command\r\n", b"SET", b"", b"")
            c.ask(OK, b"SET", b"k\0", b"")
            c.ask(OK, b"SET", b"other", b"")
            c.ask(b":1\r\n", b"DEL", b"k\0")
            w.expect(bulk(frame(1, 1, b"k\0")))
            w.expect(bulk(frame(3, 2, b"k\0")))
            same(w.reader.read(1), b"")
    suite.passed("32.closure", "interleaved stored predicates, empty key, deletion, same IDs in two streams")
