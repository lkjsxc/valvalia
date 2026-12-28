"""Drive both byte parsers with identical input and check each against written answers."""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import sockets
import ownership

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPILER = os.environ["VALVALIA_COMPILER"]
CASES = []


def case(stage, raw, answer, option=0, splits=(0,)):
    for split in splits:
        CASES.append((stage, option, split, raw, answer))


def request(path, method=b"GET", fields=b"", body=b""):
    return method+b" "+path+b" HTTP/1.1\r\nHost:x\r\n"+fields+b"\r\n"+body


def response(body=b"", status=b"200 OK", head=False, close=False, allow=None):
    result = b"HTTP/1.1 "+status+b"\r\n"
    if not status.startswith(b"204"):
        result += b"Content-Length: %d\r\nContent-Type: application/octet-stream\r\n" % len(body)
    if allow:
        result += b"Allow: "+allow+b"\r\n"
    result += b"Connection: "+(b"close" if close else b"keep-alive")+b"\r\n\r\n"
    return result if head else result+body


def summary(count, closed, wire, suffix):
    return f"{count} {str(closed).lower()} {len(wire)}\n".encode()+wire+suffix


def fixtures(through):
    good = b"GET /item/7?q=x HTTP/1.1\r\n"
    for raw, answer in [
        (good, b"26 GET /item/7?q=x"),
        (b"GE(T / HTTP/1.1\r\n", b"400"),
        (b"GET * HTTP/1.1\r\n", b"400"),
        (b"GET /# HTTP/1.1\r\n", b"400"),
        (b"GET  / HTTP/1.1\r\n", b"400"),
        (b"GET / HTTP/1.1\n", b"400"),
        (b"GET / HTTP/1.0\r\n", b"505"),
    ]:
        case(1, raw, answer, splits=range(len(raw) + 1))

    for invalid in (b"/echo/%", b"/echo/%gf", b"/echo/[", b"/echo/\\"):
        case(1, request(invalid), b"400")
    if through < 2:
        return
    host = b"Host:x\r\n"
    for extra, expected in [
        (b"X-Foo: \ta \t\r\n", b"x-foo:a\n"),
        (b"X:a\r\n"*7, b"x:a\n"*7),
        (b"X:a\r\n"*8, b"431"),
        (b"X:"+b"a"*126+b"\r\n", b"x:"+b"a"*126+b"\n"),
        (b"X:"+b"a"*127+b"\r\n", b"431"),
        (b"hOST:y\r\n", b"400"),
        (b"bad :value\r\n", b"400"),
    ]:
        case(2, good+host+extra+b"\r\n", expected if expected.isdigit() else b"host:x\n"+expected)
    for n in (112, 113):
        fields = [b"X:"+b"z"*126]*3 + [b"Y:"+b"z"*(n-4)]
        raw = good+host+b"\r\n".join(fields)+b"\r\n\r\n"
        assert len(raw)-len(good) == n+400
        case(2, raw, b"host:x\n"+b"\n".join(fields).lower()+b"\n" if n == 112 else b"431")
    for invalid in (b"", b"Host: \r\n", b"HOST:a b\r\n"):
        case(2, good+invalid+b"\r\n", b"400")
    for n in (256, 257):
        target = b"/"+b"x"*(n-14)
        case(2, b"GET "+target+b" HTTP/1.1\r\n"+host+b"\r\n", b"host:x\n" if n==256 else b"414")

    for valid in (b"[::1]:8080", b"loop.test:65535", b"127.0.0.1", b"a"*63):
        case(2, good+b"Host:"+valid+b"\r\n\r\n", b"host:"+valid+b"\n")
    for invalid in (b"a"*64, b"[:::]", b"site:65536", b"-site", b"a..b", b"site:"):
        case(2, good+b"Host:"+invalid+b"\r\n\r\n", b"400")
    if through < 3:
        return
    for payload in (b"", b"a\0b\xff", b"p"*2048):
        head = good+host+b"Content-Length: %d\r\n\r\n" % len(payload)
        suffix = good+host+b"\r\n"
        expected = b"%d false %d\n"%(len(head)+len(payload), len(payload))+payload+suffix
        case(3, head+payload+suffix, expected, splits=range(len(head), len(head)+min(6,len(payload)+1)))
        if payload:
            case(3, head+payload[:-1], b"400")
    for bad, answer in [(b"-1", b"400"), (b"2049", b"413"), (b"1\r\nContent-Length: 1", b"400")]:
        case(3, good+host+b"Content-Length: "+bad+b"\r\n\r\nx", answer)

    if through < 4:
        return
    transfer = good+host+b"Transfer-Encoding: Chunked\r\n"
    prefix = transfer+b"Connection: keep-alive, Close\r\n\r\n"
    wire = prefix+b"2\r\nxy\r\n3\r\nabc\r\n0\r\nX-End: yes\r\n\r\n"
    case(4, wire+good, b"%d true 5\nxyabc"%len(wire)+good,
         splits=[*range(len(prefix), len(wire)+1), 65535])
    case(4, transfer+b"Content-Length: 0\r\n\r\n0\r\n\r\n", b"400")
    for invalid in (b"g\r\n", b"0\r\n", b"2\r\nx\r\n0\r\n\r\n", b"0\r\nHost:x\r\n\r\n"):
        case(4, prefix+invalid, b"400")
    case(4, prefix+b"801\r\n", b"413")

    if through < 5:
        return
    for method, path, answer in [
        (b"GET", b"/item/new", b"new "),
        (b"GET", b"/item/:id", b"lookup :id"),
        (b"GET", b"/echo/:text", b"echo :text"),
        (b"GET", b"/echo/a%2Fb?x", b"echo a%2Fb"),
        (b"GET", b"/item/1?q", b"lookup 1"),
        (b"HEAD", b"/echo/abc", b"echo abc"),
        (b"POST", b"/echo/abc", b"post abc"),
        (b"DELETE", b"/item/new", b"405"),
        (b"GET", b"/echo/", b"404"),
        (b"GET", b"/item/1/2", b"404"),
        (b"GET", b"/other", b"404"),
    ]:
        for order in (0, 1):
            case(5, request(path, method), answer, order)

    if through < 6:
        return
    for path, answer in [
        (b"/echo/rose", b"rose"), (b"/item/new", b"create"), (b"/item/01", b"copper"),
        (b"/item/2", b"silver"), (b"/item/3", b"gold"), (b"/item/4", b"404 missing"),
        (b"/item/5x", b"400 digit at 1"), (b"/item/1000", b"400 overflow at 3"),
    ]:
        case(6, request(path), answer)
    case(6, request(b"/echo/a", b"POST", b"Content-Length: 3\r\n", b"a\0b"), b"a\0b")

    if through < 7:
        return
    mixed = (request(b"/echo/a")+request(b"/echo/x", b"POST", b"Content-Length: 4\r\n", b"over")
             +request(b"/item/x")+request(b"/echo/b")
             +request(b"/echo/x", b"POST", b"Content-Length: 3\r\n", b"yes"))
    case(7, mixed, b"count 1 limit echo 1 handle 200\ncount 2 limit post 0 413\n"
         b"count 3 limit lookup 1 handle 400\ncount 4 limit echo 2 handle 200\n"
         b"count 5 limit post 1 handle 200\n", 3)

    if through < 8:
        return
    for width in (1, 3, 17, 255):
        case(8, request(b"/echo/sky"), response(b"sky"), width)
        case(8, request(b"/item/2", b"HEAD"), response(b"silver", head=True), width)
        case(8, request(b"/empty"), response(status=b"204 No Content"), width)
        case(8, request(b"/no"), response(b"Not Found", b"404 Not Found"), width)

    for path, allow in [(b"/item/3", b"GET, HEAD"), (b"/echo/a", b"GET, HEAD, POST")]:
        case(8, request(path, b"PUT"), response(b"Method Not Allowed", b"405 Method Not Allowed", allow=allow))
    if through < 9:
        return
    one = request(b"/echo/one")
    two = request(b"/item/2")
    three = request(b"/empty")
    a, b = response(b"one"), response(b"silver")
    case(9, one+two, summary(2, False, a+b, b""), 3, (0, len(one)-1, len(one)+1))
    case(9, one+two+three, summary(2, True, a+response(b"silver", close=True), three), 2)
    case(9, one+two+three, summary(3, True, a+b+response(status=b"204 No Content", close=True), b""), 3)
    stop = request(b"/item/2", fields=b"Connection: close\r\n")
    case(9, one+stop+three, summary(2, True, a+response(b"silver", close=True), three), 3)
    for bad in (b"GET / HTTP/1.1\r\n\r\n"+three, b"GET /"):
        case(9, one+bad, summary(1, True, a+response(b"Bad Request", b"400 Bad Request", close=True), bad), 3)

    expect = request(b"/echo/a", b"POST", b"Expect: 100-continue\r\nContent-Length: 10\r\n")
    case(9, expect, summary(0, True, response(b"Expectation Failed", b"417 Expectation Failed", close=True), expect), 3)
    if through < 10:
        return
    chunk = request(b"/echo/b", b"POST", b"Transfer-Encoding: chunked\r\n",
                    b"3\r\na\0b\r\n0\r\nEnd: y\r\n\r\n")
    schedules = [
        ([(chunk[:20], 0), (chunk[20:-1], 0), (chunk[-1:], 0)], response(b"a\0b"), 1, False),
        ([(one, len(a)), (stop, 0)], a+response(b"silver", close=True), 2, True),
        ([(one+two+three, 0)], a+b+response(status=b"204 No Content", close=True), 3, True),
    ]
    for chunks, wire, count, closed in schedules:
        case(10, b"".join(data for data, _ in chunks), summary(count, closed, wire, b""), 3)
    return [(parts, wire) for parts, wire, _, _ in schedules]


def run(cmd, data):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True, timeout=150).stdout


def verify(name, results, cases):
    for stage, option, split, raw, answer in cases:
        n = int.from_bytes(results[:2], "big")
        got = results[2:2+n]
        if got != answer or len(results) < n + 2:
            raise AssertionError((name, stage, option, split, raw, answer, got))
        results = results[2+n:]
    assert not results, (name, results)


def encode(cases):
    return b"".join(struct.pack(">BBHH", s, o, cut, len(data)) + data
                    for s, o, cut, data, _ in cases)


def workloads():
    payload = b"abcdefgh"*32
    chunks = (b"10\r\n"+payload[:16]+b"\r\n")*16+b"0\r\n\r\n"
    post = request(b"/echo/a", b"POST", b"Transfer-Encoding: chunked\r\n", chunks)
    return [
        (11, 100, 0, request(b"/echo/red")*100,
         summary(100, True, response(b"red")*99+response(b"red", close=True), b"")),
        (11, 1, 65535, post, summary(1, True, response(payload, close=True), b"")),
        (11, 50, 0, request(b"/item/1")*50,
         summary(50, True, response(b"copper")*49+response(b"copper", close=True), b"")),
    ]


def timings(engine, oracle):
    cases = workloads()
    data = encode(cases)
    verify("Rust speed", run([oracle], data), cases)
    timed = run([COMPILER, "run", HERE/"bench.vva", "--engine", engine, "--grant", "input",
                 "--grant", "out", "--grant", "clock"], data)
    for label, test in zip(("100 routes", "byte chunks", "50 lookups"), cases):
        elapsed, _, timed = timed.partition(b"\n")
        size = int.from_bytes(timed[:2], "big")+2
        verify(label, timed[:size], [test])
        timed = timed[size:]
        print(engine, label, int(elapsed), "ns", flush=True)
    assert not timed


def paired_cases():
    a = request(b"/echo/red")
    b = request(b"/item/2")
    upload = request(b"/echo/u", b"POST", b"Content-Length: 1025\r\n", b"u"*1025)
    chunk = request(b"/echo/u", b"POST", b"Transfer-Encoding: chunked\r\n", b"1\r\nz\r\n0\r\n\r\n")
    first = (a+b)*32
    first_wire = ((response(b"red")+response(b"silver"))*31
                  +response(b"red")+response(b"silver", close=True))
    second = upload+chunk+request(b"/item/3", b"HEAD")+request(b"/empty")
    second_wire = (response(b"Content Too Large", b"413 Content Too Large")
                   +response(b"z")+response(b"gold", head=True)+response(status=b"204 No Content"))
    first_prefix = len((response(b"red")+response(b"silver"))*16)
    second_prefix = len(response(b"Content Too Large", b"413 Content Too Large"))
    return [(first, first_wire, 64, True, 0, len(first)//2+len(a)-1, first_prefix),
            (second, second_wire, 4, False, 1, len(upload)+len(chunk)-1, second_prefix)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, default=13)
    parser.add_argument("--timings-only", action="store_true")
    args = parser.parse_args()
    schedules = fixtures(args.through)
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as tmp:
        oracle = Path(tmp) / "oracle"
        run(["rustc", "--edition=2021", "-Aunused", HERE / "witness.rs", "-o", oracle], b"")
        if args.through >= 11:
            timings(args.engine, oracle)
        if args.timings_only:
            return
        data = encode(CASES)
        verify("rust", run([oracle], data), CASES)
        cmd = [COMPILER, "run", HERE / "main.vva", "--engine", args.engine,
               "--grant", "input", "--grant", "out"]
        oversized = struct.pack(">BBHH", 1, 0, 0, 8193)
        verify(args.engine, run(cmd, data+oversized), CASES+[(0, 0, 0, oversized, b"oversized record")])
        if schedules:
            sockets.exercise(COMPILER, HERE, args.engine, schedules)
        if args.through >= 12:
            ownership.check(COMPILER, ROOT, tmp)
        if args.through >= 13:
            batch = paired_cases()
            replay = [(13, 64, 0, raw, summary(n, close, wire, b""))
                      for raw, wire, n, close, *_ in batch]
            verify("Rust pairs", run([oracle], encode(replay)), replay)
            sockets.paired(COMPILER, HERE, args.engine, batch)
        print(f"{args.engine} through {args.through} PASS {len(CASES)} replay cases with Rust")


if __name__ == "__main__":
    main()
