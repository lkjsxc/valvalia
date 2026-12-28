"""Compare serial and parallel execution and observe the native thread count."""
from pathlib import Path
import subprocess
import time

from fixtures import paired, blob, series


def expected(run, out, data):
    batch = b"".join(b"\x08" + blob(series(data, (name, []))) for name in (b"left", b"right"))
    lines = run([out / "model"], batch).splitlines()
    a, b = [int(line.split()[1]) for line in lines]
    assert (a, b) == (50, 58)
    return f'{a} {b} {a} {b} {b} {a}\n'.encode()


def observe(exe, data, want):
    # Linux reports each task in this directory. Sample only our own child.
    peak = 0
    with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        try:
            child.stdin.write(data)
            child.stdin.close()
            deadline = time.monotonic() + 10
            tasks = Path(f'/proc/{child.pid}/task')
            while child.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError('parallel trial')
                try:
                    peak = max(peak, len(list(tasks.iterdir())))
                except FileNotFoundError:
                    break
                time.sleep(0.0001)
            child.wait(timeout=2)
            got = child.stdout.read()
            assert child.returncode == 0 and got == want, got
        finally:
            if child.poll() is None:
                child.kill()
    return peak


def verify(run, compiler, engine, here, out):
    data = paired(12)
    want = expected(run, out, data)
    (out / 'paired.wasm').write_bytes(data)
    grants = ['--grant', 'input', '--grant', 'out', '--grant', 'threads=2']
    got = run([compiler, 'run', here / 'parallel.vva', '--engine', engine, *grants], data)
    assert got == want, (want, got)
    print('PASS serial / left-right / right-left', got.decode().strip())
    if engine == 'native':
        exe = out / 'parallel'
        run([compiler, 'build', here / 'parallel.vva', *grants, '-o', exe])
        data = paired(12000)
        want = expected(run, out, data)
        # Extend the sampling window without changing the two instance results.
        for _ in range(5):
            if observe(exe, data, want) >= 2:
                print('PASS observed two Linux tasks in native child')
                return
        raise SystemExit('no native two-thread observation')
