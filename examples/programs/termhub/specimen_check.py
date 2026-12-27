"""Stage-local source comparisons with exact output and negative controls."""
from pathlib import Path
import subprocess as sp
import tempfile

from check import COMPILER, HERE, TARGET

FIX = HERE/'fixtures'


def run(engine, entry, expected, data=None):
    args = [COMPILER, 'run', entry, '--engine', engine, '--grant', 'out']
    if data is not None:
        args += ['--grant', 'input']
    proc = sp.run(args, input=data, capture_output=True, timeout=90)
    assert proc.returncode == 0 and proc.stdout == expected, (proc.stdout, proc.stderr)


def probe(engine, source, text, expected, reason, filename='probe.vva'):
    path = source.parent/filename
    assert path != source
    path.write_text(text)
    proc = sp.run([COMPILER, 'check', path], capture_output=True, timeout=90)
    if proc.returncode == 0 and expected is not None:
        run(engine, path, expected)
        print(filename, 'accepted', flush=True)
    else:
        err = proc.stderr.decode()
        print(err[:650], flush=True)
        assert proc.returncode == 1 and reason in err, err


def project(engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        source = Path(d)/'projection.vva'
        text = (FIX/source.name).read_text()
        source.write_text(text)
        expected = b'\0bcdaa'
        run(engine, source, expected)
        expr = 'row.iter().map(|i| &data[*i..*i+2]).collect()'
        start, stop = text.index('    let mut rows'), text.index('\n}')
        nested = text[:start] + '    plan.iter().map(|row| ' + expr[:-2] + '::<Vec<&[u8]>>()).collect()' + text[stop:]
        probe(engine, source, nested, expected, 'E_BORROW returned view differs', 'nested.vva')
        named = text.replace(expr, expr[:-2] + "::<Vec<&'a [u8]>>()")
        probe(engine, source, named, expected, 'E_UNSUPPORTED explicit named-region', 'named.vva')
        escape = text.replace('    let data', '    let rows = { let data').replace(
            'let rows = { let plan', 'let plan')
        probe(engine, source, escape, None, 'E_BORROW', 'escape.vva')


def chosen(engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        source = Path(d)/'chosen.vva'
        (source.parent/'piece.vva').write_bytes((FIX/'piece.vva').read_bytes())
        text = (FIX/source.name).read_text()
        source.write_text(text)
        expected = b'\0bcd'
        run(engine, source, expected)
        dyn = text.replace('Selector<F> { pick: F }',
                           "Selector { pick: Box<dyn Fn(usize) -> Result<&'static [u8], ()>> }")
        dyn = dyn.replace('pick: |i: usize| piece::pick(data, i)',
                          'pick: Box::new(move |i: usize| piece::pick(data, i))')
        probe(engine, source, dyn, expected, 'E_UNSUPPORTED static lifetime constraint', 'erased.vva')
        moved = text.replace('match Piece::select(data, first) { Ok(v) => v, Err(_) => return None }',
                             'Piece::select(data, first).ok()?')
        probe(engine, source, moved, expected, 'E_SEAL', 'moved.vva')
        for name, expr in [('forge', 'Piece { data }'), ('inspect', 'v.data')]:
            probe(engine, source, text.replace('Some(v.read().len())', f'let bad = {expr}; Some(v.read().len())'),
                  None, 'E_SEAL', name+'.vva')
        nominal = dyn.replace("Result<&'static [u8], ()>", 'Result<Part, ()>')
        nominal = nominal.replace('struct Selector', "struct Part { bytes: &'static [u8] }\nstruct Selector")
        nominal = nominal.replace('piece::pick(data, i)', 'piece::pick(data, i).map(|bytes| Part { bytes })')
        nominal = nominal.replace('out.write(v);', 'out.write(v.bytes);').replace('unwrap().is_empty()', 'unwrap().bytes.is_empty()')
        probe(engine, source, nominal, expected, 'E_UNSUPPORTED dyn closures returning views', 'nominal.vva')
        run(engine, FIX/'match.vva', b'42\n')
        for name in ('closure.vva', 'unwrap.vva'):
            probe(engine, source, (FIX/name).read_text(), b'42\n', 'E_SEAL', name)


def paths(engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        source = Path(d)/'exit.vva'
        text = (FIX/source.name).read_text()
        source.write_text(text)
        expected = b'bcefbcefhi'
        run(engine, source, expected)
        for name, variant in [
            ('conditional', text.replace('return;', "if !row.is_empty() { return; }")),
            ('scoped', text.replace('let row', '{ let row').replace('buf.clear();', '} buf.clear();')),
        ]:
            path = source.parent/(name+'.vva')
            path.write_text(variant)
            run(engine, path, expected)
        conflict = text.replace('out.write(row); return;', 'buf.clear(); out.write(row); return;')
        probe(engine, source, conflict, None, 'E_BORROW', 'conflict.vva')


PEER = 'b3ee8cd78201b627bdcc2246d4b6aebe2f804587'


def stage(root, *files):
    peer = 'examples/programs/cachelog'
    with tempfile.TemporaryFile(dir=root) as archive:
        sp.run(['git', 'archive', PEER, peer, 'LICENSE', 'NOTICE'], stdout=archive,
               check=True, timeout=15)
        archive.seek(0)
        sp.run(['tar', '-xf', '-', '-C', root], stdin=archive, check=True, timeout=15)
    for name in ('LICENSE', 'NOTICE', peer+'/receipt_set.vva'):
        raw = sp.check_output(['git', 'show', PEER+':'+name], timeout=15)
        assert (root/name).read_bytes() == raw
    (root/'receipt_set.vva').write_bytes(raw)
    for name in files:
        (root/name).write_bytes((FIX/name).read_bytes())
    return root/files[0]


def join(engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        entry = stage(Path(d), 'join.vva', 'page.vva')
        pages = {0: b'aa\0', 3: b'bcd'}
        encoded = b''.join(pos.to_bytes(8, 'little')+body for pos, body in pages.items())
        run(engine, entry, encoded*2 + (3).to_bytes(8, 'little')+b'!')


def late(engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        entry = stage(Path(d), 'late.vva', 'page.vva', 'batch.vva')
        expected = b'!' + b''.join(i.to_bytes(8, 'little') for i in (0, 2, 5))
        run(engine, entry, expected+b'!'+(5).to_bytes(8, 'little'))
        page = entry.parent/'page.vva'
        page.write_text(page.read_text().replace('type Position = u64', 'type Position = u32')
                        .replace('-> u64 { self.pos }', '-> u32 { self.pos as u32 }'))
        probe(engine, entry, entry.read_text(), None, 'E_TRAIT associated-type equality binding does not match', 'mismatch.vva')
        run(engine, FIX/'scope.vva', b'ok')
        probe(engine, entry, (FIX/'holder.vva').read_text(), b'ok', 'E_BORROW', 'holder.vva')


def span_case(n, split):
    data = bytes(range(240))
    rows = [(3, 8), (7, 7), (7, 247), (10, 13), (246, 247)] * (n//5+1)
    rows = rows[:n]
    if n > 100:
        rows = [(7+i%4, 247) for i in range(n)]
    words = []
    for start, end in rows:
        page = b'' if start < 7 else data[start-7:end-7]
        words.append(bytes([max(start, 7), len(page)]) + sum(page).to_bytes(6, 'little'))
    return (split.to_bytes(4, 'little') + data + b''.join(map(bytes, rows)), b''.join(words))


def spans(engine):
    from scan_check import observe
    entry = FIX/'spans.vva'
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        for width in (1, 2):
            grants = ['--grant', 'input', '--grant', 'out', '--grant', f'threads={width}']
            ir = root/f'span{width}.vvair'
            sp.run([COMPILER, 'ir', entry, '-o', ir], check=True, timeout=90)
            for n, split in [(5, 2), (3, 0), (5, 5), (0, 0)]:
                data, expected = span_case(n, split)
                got = sp.run([COMPILER, 'run', ir, '--engine', engine, *grants],
                             input=data, capture_output=True, timeout=90, check=True)
                assert got.stdout == expected
            print('verified spans width', width)
        if engine == 'native':
            binary = root/'spans'
            sp.run([COMPILER, 'build', ir, *grants, '-o', binary], check=True, timeout=90)
            observe(binary, root, span_case(65536, 32768))
        source = root/'spans.vva'
        probe(engine, source, entry.read_text().replace('7, b, right)', '7, b, left)'),
              None, 'E_BORROW left.* conflicts with exclusive borrow', 'overlap.vva')


def transcript(count, width):
    frames = [bytes([0])+bytes((17+31*i+j) % 256 for j in range(1, width)) for i in range(count)]
    data = b''.join(frames)
    # Every page crosses a frame edge except the final short one.
    answer = b''.join(start.to_bytes(8, 'little')+data[start:start+width]
                      for start in range(1, len(data), width))
    return bytes([width, 0])+data, answer


def timed(args, data, root):
    import os
    import signal
    import time

    def expired(*_):
        raise TimeoutError(args)

    with tempfile.TemporaryFile(dir=root) as source, tempfile.TemporaryFile(dir=root) as dest:
        source.write(data)
        source.seek(0)
        previous = signal.signal(signal.SIGALRM, expired)
        signal.alarm(120)
        try:
            start = time.monotonic_ns()
            with sp.Popen(args, stdin=source, stdout=dest) as child:
                try:
                    pid, status, usage = os.wait4(child.pid, 0)
                    elapsed = time.monotonic_ns()-start
                    child.returncode = os.waitstatus_to_exitcode(status)
                except BaseException:
                    child.kill()
                    raise
            assert pid == child.pid and child.returncode == 0
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)
        dest.seek(0)
        return dest.read(), elapsed, usage.ru_maxrss


def build(engine, source, clock=False):
    root = source.parent
    ir = source.with_suffix('.vvair')
    binary = source.with_suffix('.elf')
    grants = ['--grant', 'input', '--grant', 'out']
    if clock:
        grants += ['--grant', 'clock']
    _, emit, rss = timed([COMPILER, 'ir', source, '-o', ir], b'', root)
    print('emit', source.name, emit, rss, flush=True)
    if engine == 'interpreter':
        return [COMPILER, 'run', ir, '--engine', engine, *grants]
    _, ns, rss = timed([COMPILER, 'build', ir, *grants, '-o', binary], b'', root)
    print('build', source.name, ns, rss, flush=True)
    return [binary]


def scale(engine):
    import hashlib
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        cmd = build(engine, stage(root, 'work.vva', 'page.vva'))
        for count in (32, 320):
            data, expected = transcript(count, 16)
            for i in range(4):
                answer, ns, rss = timed(cmd, data, root)
                assert answer == expected
                print('scale', engine, count, len(data)-2, len(answer), i, ns, rss,
                      hashlib.sha256(answer).hexdigest(), flush=True)
        for data in (b'', bytes([16, 0, 1]), transcript(321, 16)[0]):
            assert timed(cmd, data, root)[0] == b''


def instrument(entry):
    """Keep the measured work byte-identical between clocks."""
    text = entry.read_text().replace('mut out: Stdout)', 'mut out: Stdout, mut clock: Clock)')
    for i, name in enumerate(('offsets = locate', 'stops = clip', 'pages = copy_pages',
                              'set = insert', 'mut bytes = Vec')):
        site = '    let '+name
        assert text.count(site) == 1
        text = text.replace(site, f'    let t{i} = clock.nanoseconds().unwrap();\n'+site)
    times = ''.join(f'    out.write(&((t{i+1}-t{i}) as u64).to_le_bytes());\n' for i in range(4))
    entry.write_text(text.replace('    out.write(&bytes);', times+'    out.write(&bytes);'))


def phases(engine):
    import struct
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        entry = stage(root, 'work.vva', 'page.vva')
        instrument(entry)
        cmd = build(engine, entry, True)
        for width in (16, 4):
            data, expected = transcript(320, width)
            for i in range(4):
                answer, ns, rss = timed(cmd, data, root)
                assert answer[32:] == expected
                print('phases', engine, width, i, *struct.unpack('<4Q', answer[:32]),
                      ns, rss, flush=True)


def reduced(engine):
    for variant in ('linear', 'ordered'):
        with tempfile.TemporaryDirectory(dir=TARGET) as d:
            root = Path(d)
            source = root/(variant+'.vva')
            text = (FIX/'linear.vva').read_text()
            if variant == 'ordered':
                text = text.replace('for &n in rows { if n == pos { return false; } }',
                                    'if !rows.is_empty() { return rows[rows.len()-1] < pos; }')
            source.write_text(text)
            cmd = build(engine, source, True)
            for count in (32, 320):
                expected = b''.join((1+16*i).to_bytes(8, 'little') for i in range(count))
                for i in range(4):
                    answer, ns, rss = timed(cmd, count.to_bytes(2, 'little'), root)
                    assert answer[8:] == expected
                    print('reduce', engine, variant, count, i, int.from_bytes(answer[:8], 'little'),
                          ns, rss, flush=True)


def prediction(engine):
    import struct
    for variant in ('linear', 'ordered'):
        with tempfile.TemporaryDirectory(dir=TARGET) as d:
            root = Path(d)
            source = stage(root, 'work.vva', 'page.vva', 'ordered.vva')
            if variant == 'ordered':
                text = source.read_text().replace('use receipt_set::ReceiptSet;',
                                                  'mod ordered;\nuse ordered::Ordered;')
                text = text.replace('ReceiptSet<Page>', 'Ordered').replace('ReceiptSet::<Page>', 'Ordered')
                source.write_text(text)
            instrument(source)
            cmd = build(engine, source, True)
            for count, width in ((32, 16), (320, 16), (320, 4)):
                data, expected = transcript(count, width)
                for i in range(4):
                    answer, ns, rss = timed(cmd, data, root)
                    assert answer[32:] == expected
                    values = struct.unpack('<4Q', answer[:32])
                    print('retime', engine, variant, count, width, i, values[3], sum(values),
                          ns, rss, flush=True)
