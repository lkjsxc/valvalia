"""Independent reader log. An offered record is not a durable acknowledgement."""
from dataclasses import dataclass
from pathlib import Path
import tempfile

from check import HERE, TARGET, compile_ir, record, snapshot
from journal_check import validate
from sink_check import channels, Framed


def item(i):
    return f'frame docs 1 {i} {i}', f'row {i}\x00界\n.\n'.encode()


def publish(c, first, last):
    frames = [item(i) for i in range(first, last+1)]
    c.expect('feed docs', frames, b''.join(snapshot(i, item(i)[1]) for i in range(first, last+1)))


@dataclass
class Reader:
    label: str
    minimum: int
    ack: int
    epoch: int = 1
    delivered: int = 0

    def __post_init__(self):
        self.scanned = self.ack

    def start(self, c):
        c.expect(f'follow {self.label} docs {self.minimum} {self.ack}', [])

    def position(self, c):
        c.expect('position '+self.label,
                 [f'position {self.label} {self.epoch} {self.ack} {self.scanned} {self.delivered}'])

    def offer(self, count, keep=8):
        low = max(0, count-keep)
        result = []
        if self.scanned < low:
            result.append(f'gap docs frame {self.scanned+1} {low}')
        if not self.delivered or self.delivered < low:
            self.delivered = next((i for i in range(max(low, self.scanned)+1, count+1)
                                   if i >= self.minimum), 0)
            if not result:
                self.scanned = self.delivered-1 if self.delivered else count
            elif not self.delivered:
                self.delivered = low
        if self.delivered > low:
            result.append(item(self.delivered))
        return [*result, f'cursor {self.label} docs {self.delivered or self.scanned}']

    def pull(self, c, count, keep=8):
        c.expect('pull '+self.label, self.offer(count, keep))
        self.position(c)

    def confirm(self, c):
        assert self.delivered
        c.expect(f'confirm {self.label} {self.epoch} {self.delivered}', [])
        self.ack = self.scanned = self.delivered
        self.delivered = 0


def interrupted(engine, ir):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        grant = ['--grant', f'store={d}']
        a, b = Reader('a', 6, 4), Reader('b', 6, 6, 2)
        with channels(engine, ir, grant, crash=True) as (c, observer, _):
            c.expect('replay docs', ['open docs 1'])
            publish(c, 1, 8)
            a.start(c)
            b.start(c)
            a.pull(c, 8)
            c.expect('confirm a 1 5', ['reject'])
            c.expect('confirm a 1 7', ['reject'])
            a.confirm(c)
            a.pull(c, 8)
            b.pull(c, 8)
            # The mirror observes completion. Leave the actual reply unread.
            c.channel.sendall(record('confirm b 2 7') + record('position b'))
            mirror = Framed(None, observer)
            for _ in range(64):
                if mirror.get() == 'position b 2 7 7 0':
                    break
            else:
                raise AssertionError('missing acknowledgement barrier')
            assert mirror.get() == 'done'
            b.ack = b.scanned = 7
            b.delivered = 0
        validate(Path(d)/'sealed')
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('confirm b 2 7', [])
            b.pull(c, 8)
            returned = c.run('pull a')
            expected = a.offer(8)
            if returned == expected:
                a.position(c)
                a.pull(c, 8)
                a.confirm(c)
                c.expect('confirm a 1 7', [])
                a.pull(c, 8)
            return returned, expected


def oracle(pair):
    got, expected = pair
    assert got == expected == [item(7), 'cursor a docs 7'], pair


def mutation(source, scratch, module, original, replacement):
    for path in HERE.glob('*.vva'):
        text = path.read_text()
        if path.name == module:
            assert text.count(original) == 1
            text = text.replace(original, replacement)
        (scratch/path.name).write_text(text)
    return compile_ir(scratch/source, 'early')


def deliveries(engine):
    oracle(interrupted(engine, compile_ir(HERE/'stored.vva', 'stored')))
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        ir = mutation('stored.vva', Path(d), 'cursors.vva', '(c.after, c.pending, c.confirmed)',
                      'if c.pending == 0 { (c.after, 0, c.confirmed) } else { (c.pending, 0, c.pending) }')
        bad = interrupted(engine, ir)
    try:
        oracle(bad)
    except AssertionError:
        assert bad == ([item(8), 'cursor a docs 8'], [item(7), 'cursor a docs 7'])
    else:
        raise AssertionError('advance on send survived')
    print('ack 6 redelivered 7, mutant returned 8, ack 7 both 8, lost reply and duplicate', flush=True)


def ack_brand(engine):
    import subprocess as sp
    from check import COMPILER
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        src = Path(d)/'ack.vva'
        for module in ('readers.vva', 'delivery.vva'):
            (src.parent/module).write_bytes((HERE/module).read_bytes())
        text = (HERE/'fixtures/ack.vva').read_text()
        src.write_text(text)
        ir = compile_ir(src, 'ack')
        good = sp.run([COMPILER, 'run', ir, '--engine', engine, '--grant', 'out'],
                      capture_output=True, check=True, timeout=60)
        assert good.stdout == b'3 7\n'
        src.write_text(text.replace('lookup(&local,', 'lookup(&foreign,'))
        bad = sp.run([COMPILER, 'check', src], capture_output=True, timeout=60)
        diagnostic = bad.stderr + bad.stdout
        assert bad.returncode and b'ack.vva:12:' in diagnostic and b'E_BRAND foreign arena handle' in diagnostic, diagnostic
        print('local ack 3 7, foreign rejected', diagnostic.splitlines()[0].decode(), flush=True)


def reuse(c, keep):
    c.expect('replay docs', ['open docs 1'])
    publish(c, 1, 8)
    first = Reader('same', 7, 6)
    other = Reader('other', 7, 6, 2)
    for reader in (first, other):
        reader.start(c)
        reader.pull(c, 8, keep)
    c.expect('unfollow same', [])
    current = Reader('same', 7, 6, 3)
    current.start(c)
    current.pull(c, 8, keep)
    c.expect('confirm same 1 7', ['reject'])
    current.position(c)
    other.confirm(c)
    other.pull(c, 8, keep)
    current.confirm(c)
    return current, other


def epochs(engine):
    from check import program
    ack_brand(engine)
    with program(engine, compile_ir(HERE/'main.vva', 'hub')) as (c, _):
        reuse(c, 4)
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        grant = ['--grant', f'store={d}']
        with channels(engine, ir, grant) as (c, _, _):
            current, other = reuse(c, 8)
            c.expect('unfollow same', [])
        with channels(engine, ir, grant) as (c, _, _):
            current = Reader('same', 7, 6, 4)
            current.start(c)
            current.pull(c, 8)
            c.expect('confirm same 3 7', ['reject'])
            current.position(c)
            other.confirm(c)
            other.position(c)
            current.confirm(c)
    print('live and stored epoch reuse, stale 1 and 3 rejected, other advanced', flush=True)


def preview(c, label, first, next_seq, *rows):
    from journal_check import decode_range
    [(head, data)] = c.run(f'preview {label} {first}')
    assert head == f'range docs {first} {next_seq}'
    expected = [('frame', i, 1, i, item(i)[1]) if isinstance(i, int) else ('gap', *i) for i in rows]
    assert decode_range(data) == expected


def gaps(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        grant = ['--grant', f'store={d}']
        mixed = Reader('mixed', 12, 0)
        empty = Reader('empty', 99, 0, 2)
        with channels(engine, ir, grant) as (c, _, _):
            mixed.start(c)
            empty.start(c)
            c.expect('replay docs', ['open docs 1'])
            publish(c, 1, 17)
            c.expect('preview mixed 0', ['reject'])
            c.expect('preview mixed 18', ['reject'])
            preview(c, 'mixed', 1, 16, (1, 9), 12, 13, 14, 15)
            preview(c, 'mixed', 16, 0, 16, 17)
            preview(c, 'empty', 4, 0, (4, 9))
            mixed.position(c)
            mixed.pull(c, 17)
            empty.pull(c, 17)
            publish(c, 18, 18)
        with channels(engine, ir, grant) as (c, _, _):
            preview(c, 'mixed', 3, 16, (3, 10), 12, 13, 14, 15)
            for reader in (mixed, empty):
                reader.pull(c, 18)
                reader.confirm(c)
                reader.pull(c, 18)
    print('9 lost including nonmatches, mixed views through gap, rollover to 10, gap-only ack', flush=True)
