"""Compare transcript pages and an actual Build Mill trace with independent lists."""
from pathlib import Path
import subprocess as sp
import tempfile

from byte_check import feed
from check import COMPILER, HERE, TARGET, compile_ir
from journal_check import decode_range
from sink_check import channels

MILL = 'dc77774c968d35aba175f7cec28a14cb5dccde5a'


def windows(engine):
    frames = [f'page {i}\n.\n'.encode() for i in range(1, 8)]
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        with channels(engine, ir, ['--grant', f'store={d}']) as (c, _, _):
            c.expect('replay docs', ['open docs 1'])
            feed(c, 'docs', 1, frames)
            expected = [('frame', i, 1, i, data) for i, data in enumerate(frames, 1)]
            for width in (1, 3):
                seen = []
                while True:
                    first = len(seen)+1
                    [(head, data)] = c.run(f'frames docs {first} {width}')
                    rows = decode_range(data)
                    assert rows == expected[first-1:first-1+width]
                    assert head == f'range docs {first} {first+len(rows) if rows else 0}'
                    if not rows:
                        break
                    seen.extend(rows)
                assert seen == expected

    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        with tempfile.TemporaryFile(dir=d) as archive:
            sp.run(['git', 'archive', MILL, 'examples/programs/buildmill', 'LICENSE', 'NOTICE'],
                   stdout=archive, check=True, timeout=15)
            archive.seek(0)
            sp.run(['tar', '-xf', '-', '-C', root], stdin=archive, check=True, timeout=15)
        peer = root/'examples/programs/buildmill'
        for name in ('window.vva', 'mill_pages.vva'):
            assert not (peer/name).exists()
            (peer/name).write_bytes((HERE/name).read_bytes())
            assert (peer/name).read_bytes() == (HERE/name).read_bytes()
        for name in ('src', 'work'):
            (root/name).mkdir()
        (root/'src/input').write_bytes(b'event')
        ir = compile_ir(peer/'mill_pages.vva', 'mill-pages')
        got = sp.run([COMPILER, 'run', ir, '--engine', engine, '--grant', f'src={root}/src',
                      '--grant', f'work={root}/work', '--grant', 'out'], capture_output=True,
                     timeout=60, check=True).stdout.decode().splitlines()
        events = ['run a cold', 'run b cold', 'run c cold', 'generation 1']
        want = []
        for width in (1, 3):
            for i in range(0, len(events), width):
                rows = events[i:i+width]
                want.extend([f'{width} {i} {len(rows)}', *rows])
            want.append(f'{width} {len(events)} 0')
        assert got == want, got
    print('same Window library, seven frames and four build events at widths 1 and 3 plus empty tails')
