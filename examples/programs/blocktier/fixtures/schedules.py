"""Compare a published batch with independent logical and disk results."""
from pathlib import Path
import subprocess
import time

from .reference import Clock, Volume, digest, intent, seal


def encode(rows):
    return ('\n'.join(rows)+'\n').encode()


def expected(script):
    lines = script.splitlines()
    _, *pair = lines[0].split()
    volume = Volume()
    stable = volume.image()
    trace = []
    logical = []
    cache = Clock(trace)

    def publish():
        nonlocal stable
        for slot in range(3):
            cache.flush(slot)
        volume.epoch += 1
        pages = volume.image()
        changed = [i for i, old in enumerate(stable) if old != pages[i]]
        for pos, page in enumerate(changed):
            trace.extend([f'intent {2*pos} {page}', f'intent {2*pos+1} {page}'])
        trace.extend(f'install {page}' for page in changed)
        trace.extend(f'erase {i}' for i in range(2*len(changed)))
        trace.append(f'sync {volume.epoch}')
        stable = pages

    for path in sorted(pair):
        volume.create(path, False)
        volume.io(path, 0, b'.'*64, cache)
    publish()
    edits = {name: [] for name in pair}
    for line in lines[1:]:
        if line.startswith('patch '):
            _, path, start, length, seed = line.split()
            edits[path].append((int(start), int(length), int(seed)))
            continue
        if line != 'publish':
            raise ValueError(line)
        seen = bytearray()
        rows = []
        original = [digest(volume.files[name]) for name in pair]
        for name in pair:
            page = volume.files[name][:]
            count = 0
            for start, length, seed in edits[name]:
                count += length
                for j in range(length):
                    offset = (start + j*17) & 63
                    seen.append(volume.files[name][offset])
                    page[offset] ^= (seed + 31*j + (j >> 6)) & 255
            rows.append(f'writer {name} {count} {digest(page)}')
            volume.io(name, 0, bytes(page), cache)
            edits[name].clear()
        rows.insert(0, f'snapshot {volume.epoch} {original[0]} {original[1]} {digest(seen)}')
        trace.extend(rows)
        logical.extend(rows)
        publish()
    trace.append('ok')
    trace.extend(volume.tree())
    logical.extend(volume.tree())
    return (encode(trace), encode(logical), b''.join(stable)+bytes(98*64),
            b''.join(cache.data))


def observe(cmd, data, directory):
    # Count tasks only for this invocation and its direct children, after
    # program entry has created the cache. No process arguments are read.
    peak = 0
    deadline = time.monotonic()+90
    with (directory/'out').open('wb') as out:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=out) as proc:
            try:
                proc.stdin.write(data)
                proc.stdin.close()
                children = Path(f'/proc/{proc.pid}/task/{proc.pid}/children')
                while proc.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError('parallel observation')
                    if (directory/'cache.img').exists():
                        try:
                            for pid in [proc.pid, *children.read_text().split()]:
                                tasks = Path(f'/proc/{pid}/task')
                                peak = max(peak, len(list(tasks.iterdir())))
                        except (FileNotFoundError, ProcessLookupError):
                            pass
                    time.sleep(0.0005)
            finally:
                if proc.poll() is None:
                    proc.kill()
            if proc.returncode:
                raise SystemExit(f'parallel observer exit {proc.returncode}')
    print(f'native peak of {peak} tasks in one process')
    if peak < 3:
        raise SystemExit('three simultaneous tasks not observed')
    return (directory/'out').read_bytes()


def check(run, compare, compiler, here, work, model, engine, monitor):
    variants = (here/'fixtures'/'13').read_text().strip().split('\n\n')
    if len(variants) != 2:
        raise SystemExit('expected two schedules')
    if monitor:
        variants.append('parallel\npair /a /b\npatch /a 0 1000000 10\n'
                        'patch /b 0 1000000 3\npublish')
    results = []
    for i, section in enumerate(variants):
        path = work/f'schedule{i}'
        path.mkdir()
        _, script = section.split('\n', 1)
        trace, logical, disk, cache = expected(script)
        compare('sequential Rust', logical, run([model], section.encode()))
        (path/'expected').write_bytes(trace)
        command = [compiler, 'run', here/'main.vva', '--entry', 'parallel',
                   '--engine', engine, '--grant', 'input', '--grant', 'out',
                   '--grant', 'files='+str(path), '--grant', 'threads=4']
        if i == 2:
            actual = observe(command, script.encode(), path)
        else:
            actual = run(command, script.encode())
        compare('parallel trace', actual, trace)
        compare('published main image', (path/'main.img').read_bytes(), disk)
        compare('published cache', (path/'cache.img').read_bytes(), cache)
        results.append(actual)
        print(engine, 'schedule', i+1, actual.split(b'tree\n')[-1].splitlines())
    compare('same final tree', results[0].split(b'tree\n')[-1], results[1].split(b'tree\n')[-1])
    if results[0].split(b'snapshot 2 ')[1].splitlines()[0] == results[1].split(b'snapshot 2 ')[1].splitlines()[0]:
        raise SystemExit('reader schedules did not differ')
    restart(run, compare, compiler, here, work, engine, results[0].split(b'tree\n')[-1])


def restart(run, compare, compiler, here, work, engine, tree):
    path = work/'restart'
    path.mkdir()
    disk = (work/'schedule0'/'main.img').read_bytes()
    # An empty sync changes just the epoch. Give resume the complete
    # journal and verify it installs the new header and clears the log.
    header = bytearray(disk[:64])
    header[2] = 4
    new = seal(bytes(header))
    record = intent(0, new)
    start = 49*64
    header[13] += 1
    sources = {
        'clean.img': disk,
        'partial.img': disk[:start] + record[:64] + disk[start+64:],
        'source.img': disk[:start] + record + disk[start+128:],
        'damaged.img': seal(bytes(header)) + disk[64:],
    }
    for name, data in sources.items():
        (path/name).write_bytes(data)
    catalog = (b'directory 0\n'
               b'slot 0 east node 1 generation 4 bytes 64 0:0+1\n'
               b'slot 1 west node 2 generation 4 bytes 64 0:1+1\ntree\n' + tree)
    expected = (b'recover clean.img\njournal empty\nepoch 3 free 5 30\n' + catalog
                + b'recover partial.img\njournal discarded\nepoch 3 free 5 30\n' + catalog
                + b'recover source.img\njournal replay 1\nredo 0 0\nepoch 4 free 5 30\n' + catalog
                + b'recover damaged.img\njournal empty\ndata-count 31 30\nerror inconsistent 0\n')
    command = [compiler, 'run', here/'main.vva', '--engine', engine, '--grant', 'input',
               '--grant', 'out', '--grant', 'files='+str(path)]
    script = ('recover\n' + '\n'.join(sources) + '\n').encode()
    compare('cold inspection', run(command, script), expected)
    east = disk[17*64:18*64]
    read = b'miss 17\nfill 17 0\nread /east ' + east[:4].hex().encode() + b'\n'
    expected = (b'journal replay 1\nredo 0 0\nepoch 4 free 5 30\n' + read
                + b'hit 17 0\ncrash 4\n' + read + b'tree\n' + tree)
    script = b'resume\nread /east 0 4\nwrite /east 0 test\ncrash\nread /east 0 4\n'
    compare('resume', run(command, script), expected)
    compare('reinstalled disk', (path/'main.img').read_bytes(), new + disk[64:])
    compare('refilled cache', (path/'cache.img').read_bytes(), east + bytes(128))
    for name, data in sources.items():
        compare(name, (path/name).read_bytes(), data)
    print(engine, 'cold inspection and replay complete')
