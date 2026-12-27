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
    delivered: int = 0

    def __post_init__(self):
        self.scanned = self.ack

    def start(self, c):
        c.expect(f'follow {self.label} docs {self.minimum} {self.ack}', [])

    def position(self, c):
        c.expect('position '+self.label,
                 [f'position {self.label} {self.ack} {self.scanned} {self.delivered}'])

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
        c.expect(f'confirm {self.label} {self.delivered}', [])
        self.ack = self.scanned = self.delivered
        self.delivered = 0


def interrupted(engine, ir):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        grant = ['--grant', f'store={d}']
        a, b = Reader('a', 6, 4), Reader('b', 6, 6)
        with channels(engine, ir, grant, crash=True) as (c, observer, _):
            c.expect('replay docs', ['open docs 1'])
            publish(c, 1, 8)
            a.start(c)
            b.start(c)
            a.pull(c, 8)
            c.expect('confirm a 5', ['reject'])
            c.expect('confirm a 7', ['reject'])
            a.confirm(c)
            a.pull(c, 8)
            b.pull(c, 8)
            # The mirror observes completion. Leave the actual reply unread.
            c.channel.sendall(record('confirm b 7') + record('position b'))
            mirror = Framed(None, observer)
            for _ in range(64):
                if mirror.get() == 'position b 7 7 0':
                    break
            else:
                raise AssertionError('missing acknowledgement barrier')
            assert mirror.get() == 'done'
            b.ack = b.scanned = 7
            b.delivered = 0
        validate(Path(d)/'sealed')
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('confirm b 7', [])
            b.pull(c, 8)
            returned = c.run('pull a')
            expected = a.offer(8)
            if returned == expected:
                a.position(c)
                a.pull(c, 8)
                a.confirm(c)
                c.expect('confirm a 7', [])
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
