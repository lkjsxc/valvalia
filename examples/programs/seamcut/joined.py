"""Check joins on every grant and replay the archives actually emitted."""
from pathlib import Path
import re
import subprocess
import time

import oracle
import speed


def packet(rows):
    names, requests, answers = zip(*rows)
    return names, b'\0'.join(requests), b'\0'.join(answers)


def requests():
    for name, plan, photo, mask, goals in oracle.strip_scenes():
        answer = oracle.edit(photo, mask, goals, 'strips').encode()
        links = oracle.edit(photo, mask, goals, 'traffic').encode()
        archive = oracle.edit(photo, mask, goals).encode()
        for order in ('strips', 'parallel', 'reverse'):
            yield name+'-traffic-'+order, ('traffic '+order+' '+plan).encode(), links
            yield name+'-audit-'+order, ('audit '+order+' '+plan).encode(), answer
            if order != 'strips':
                yield name+'-'+order, (order+' '+plan).encode(), archive


def restore(names, results):
    originals = {name: ('+\n' if m else '\n') + oracle.pgm(a) + (oracle.pgm(m) if m else '')
                 for name, _, a, m, _ in oracle.strip_scenes()}
    for name, output in zip(names, results.split(b'\0'), strict=True):
        archive = output[output.index(b'P2\n'):]
        n = archive.count(b'# cut ')
        recovered = oracle.replay(archive.decode(), n).encode()
        yield name+'-restore', f'resume {n}\n'.encode()+archive, recovered
        scene, mode = name.split('-', 1)
        if mode in ('parallel', 'reverse'):
            request = ('compare'+originals[scene]).encode()+archive
            yield name+'-compare', request, oracle.verification(archive.decode()).encode()


def sample(binary, width, work, compare):
    # Use regular files so that waiting on the native process cannot block
    # either pipe. Count sampled Linux task directory entries including main.
    _, scene, answer = next(speed.cases())
    scene = scene.replace(b'measure full', b'parallel')
    answer = answer[answer.index(b'P2\n'):]
    repeats = 12
    source, target = work / 'repeat.in', work / 'repeat.out'
    source.write_bytes(b'\0'.join([scene]*repeats))
    start = time.monotonic()
    peak = samples = status_peak = 0
    with source.open('rb') as inp, target.open('wb') as out:
        with subprocess.Popen([binary], stdin=inp, stdout=out) as process:
            tasks = Path('/proc') / str(process.pid) / 'task'
            try:
                while process.poll() is None:
                    if time.monotonic()-start > 60:
                        raise TimeoutError('sampling native workers')
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                        summary = (tasks.parent / 'status').read_bytes()
                        field = re.search(rb'^Threads:\s+(\d+)$', summary, re.M)
                        if field:
                            status_peak = max(status_peak, int(field.group(1)))
                            samples += 1
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    time.sleep(0.0001)
                if process.wait(timeout=5):
                    raise ValueError(f'native exit {process.returncode}')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    compare('native repeat', ['flat']*repeats, b'\0'.join([answer]*repeats), target.read_bytes())
    print(f'native threads={width} repeated {repeats}, samples {samples}, peak tasks {peak}, '
          f'peak status Threads {status_peak}')


def check(engine, compiler, flags, ir, rust, work, run, compare):
    pairs = re.findall(rb'^@[^ ]+ par$', ir.read_bytes(), re.M)
    if not pairs:
        raise ValueError('missing paired call in emitted IR')
    print(f'{engine} IR paired calls {len(pairs)}', flush=True)
    names, data, answers = packet(requests())
    expected = work / 'joined.expected'
    expected.write_bytes(answers)
    for width in (None, 1, 2, 4):
        if width is None:
            who = 'Rust scoped'
            cmd = [rust]
        else:
            who = f'{engine} threads={width}'
            grants = ['--grant', 'input', '--grant', 'out', '--grant', f'threads={width}']
            cmd = [compiler, 'run', ir, *flags, '--engine', engine, *grants]
        results = run(cmd, data)
        compare(who, names, expected.read_bytes(), results)
        undo, actions, original = packet(restore(names, results))
        replay = work / 'replay.expected'
        replay.write_bytes(original)
        compare(who, undo, replay.read_bytes(), run(cmd, actions))
        print(f'{who} {len(names)} tables or archives, {len(names)} restores, '
              f'{len(undo)-len(names)} original comparisons, '
              f'{len(answers)} + {len(original)} bytes', flush=True)
        if engine == 'native' and width is not None:
            binary = work / f'joined-{width}'
            run([compiler, 'build', ir, *flags, *grants, '-o', binary])
            sample(binary, width, work, compare)
