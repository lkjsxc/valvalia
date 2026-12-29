"""Linux only. Count live tasks in repeated native invocations, including main."""
import os
import platform
import subprocess
import time
from check import Path, tempfile, V, FLAGS, HERE, TARGET, GRANTS, call, fixture, workers


def sample(binary, slots, tmp):
    script, expected = fixture('quiet')
    command = script.replace('compare', f'parallel {slots} reverse 1 3', 1)
    repeats = 240
    with tempfile.TemporaryFile(dir=tmp) as out, tempfile.TemporaryFile(dir=tmp) as err:
        with subprocess.Popen([binary, *([command] * repeats)], stdout=out, stderr=err) as p:
            end = time.monotonic() + 30
            counts = []
            try:
                while p.poll() is None:
                    if time.monotonic() >= end:
                        raise TimeoutError('native thread sample')
                    try:
                        count = len(os.listdir(f'/proc/{p.pid}/task'))
                    except FileNotFoundError:
                        break
                    if count:
                        counts.append(count)
                    time.sleep(0.0005)
            finally:
                if p.poll() is None:
                    p.kill()
                p.wait()
            err.seek(0)
            out.seek(0)
            error = err.read()
            if p.returncode or error:
                raise RuntimeError((p.returncode, error[:500]))
            if out.read() != (expected + '.\n').encode() * repeats:
                raise AssertionError('native replay answers')
            if not counts:
                raise RuntimeError('no positive task samples')
    return repeats, len(counts), max(counts)


def main():
    print(platform.node(), platform.machine(), 'sampled Linux tasks including main')
    TARGET.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        ir = workers.emit(Path(tmp), call, V, FLAGS, HERE)
        checked = 0
        for grant in (1, 2, 4):
            binary = Path(tmp) / f'worker-{grant}'
            call([V, 'build', ir, *FLAGS, *GRANTS, '--grant', f'threads={grant}', '-o', binary])
            for slots in (2, 4):
                repeats, samples, peak = sample(binary, slots, tmp)
                checked += repeats
                print(f'grant={grant} slots={slots} samples={samples} observed_peak={peak}'
                      f' correct={repeats}/{repeats}', flush=True)
        print(f'complete 6/6 samples {checked}/{checked} responses')


if __name__ == '__main__':
    main()
