"""Round trip from a ready input pipe through the last compact transcript byte."""
import os
import select
import subprocess as sp
import time


def specimen(distinct):
    rows = [(f"{i:015d}" if distinct else "x"*15)+"\n" for i in range(64)]
    data = b"A"+"".join(rows).encode()[1:-2]+b"C\n"
    assert len(data) == 1024 and data.count(b"\n") == 64
    return data


def compact(trace):
    return "".join(r for r in trace.splitlines(keepends=True)
                   if not r.startswith(("ask ","say ","end ")))


def timed(cmd, request, expected, repeats):
    p = sp.Popen(cmd,stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0)
    deadline = time.monotonic()+35

    def once(message, answer):
        start = time.monotonic()
        assert p.stdin.write(message) == len(message)
        result = bytearray()
        while len(result) < len(answer):
            if not select.select([p.stdout],[],[],max(0,deadline-time.monotonic()))[0]:
                raise TimeoutError(cmd)
            block = os.read(p.stdout.fileno(), len(answer)-len(result))
            if not block:
                raise EOFError(cmd)
            result.extend(block)
        elapsed = time.monotonic()-start
        assert result == answer, (result,answer)
        return elapsed
    try:
        once(b"builtin 0 -\n",b"skip 0 pass\n")
        durations = [once(request.encode(),expected.encode()) for _ in range(repeats)]
        extra, _ = p.communicate(timeout=5)
        assert not extra and p.returncode == 0
        return sum(durations)/repeats
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()


def benchmark(c, oracle):
    for distinct in (False,True):
        data = specimen(distinct)
        for unique in (False,True):
            mode = "unique" if unique else "batch"
            request = f"compact {mode} 1 both {data.hex()}\n"
            trace, _ = oracle([(1,data)],"both",unique=unique)
            expected = compact(trace)
            rust = timed([c.rust,"fast"],request,expected,30)
            elapsed = timed(c.cmd,request,expected,1 if c.engine == "interpreter" else 10)
            print(f"{c.engine} distinct={distinct} {mode} {elapsed:.7f}s rust {rust:.7f}s "
                  f"ratio={elapsed/rust:.2f} {expected.splitlines()[-1]}",flush=True)
            c.count += 2
