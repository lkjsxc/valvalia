"""Compare the persisted export table and every page with immutable byte strings."""
from pathlib import Path
import tempfile

from byte_check import feed, receipt, reply
from check import HERE, TARGET, compile_ir
from delivery_check import ledger
from journal_check import validate
from retire_check import grants
from sink_check import channels

FIRST = [b'one\0\n.\n', 'two界\n.\n'.encode()]
TAIL = b'SENTINEL\n.\n'


class Exports:
    def __init__(self, path):
        self.path = path
        self.data = {4: b''.join(FIRST)}
        self.ends = {}
        self.positions = {}

    def verify(self):
        rows = [(i, label, 3, 0, 0, 0, 0, b'') for i, label in enumerate(self.ends, 1)]
        ledger(validate(self.path/'sealed'), len(rows), *rows, offsets=self.positions,
               bounds=self.ends)

    def freeze(self, c, label):
        if label not in self.ends:
            c.expect(f'follow {label} docs 0 0', [])
            self.ends[label] = (4, len(self.data[4]))
            self.positions[label] = 0
        key, end = self.ends[label]
        epoch = list(self.ends).index(label)+1
        c.expect(f'freeze {label} {epoch}',
                 [f'frozen {label} {key} {epoch} {self.positions[label]} {end}'])
        self.verify()

    def page(self, c, label, size):
        key, end = self.ends[label]
        pos = self.positions[label]
        epoch = list(self.ends).index(label)+1
        expected = reply('docs', key, self.data[key][:end], pos, size)
        got = c.run(f'resume {label} {epoch} {size}')
        assert got == expected, (got, expected)
        self.verify()
        pos += len(expected[0][1])
        c.expect(f'ackbytes {label}', [], receipt(key, epoch, pos))
        self.positions[label] = pos
        self.verify()

    def start(self, c):
        c.expect('replay docs', ['open docs 1'])
        feed(c, 'docs', 1, FIRST)
        self.freeze(c, 'a')
        self.page(c, 'a', 3)
        feed(c, 'docs', 1, [TAIL], 3)
        self.data[4] += TAIL
        self.freeze(c, 'b')


def frozen(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        model = Exports(Path(d))
        with channels(engine, ir, grants(d)) as (c, _, _):
            model.start(c)
            model.freeze(c, 'a')
            c.expect('freeze a 2', ['expired receipt'])
            c.expect('ackbytes a', ['reject'], receipt(4, 1, len(model.data[4])))
            model.verify()
            model.page(c, 'a', 8)
            c.expect('hold a', [])
            c.expect('finish a', reply('docs', 4, b''.join(FIRST), 11, 131072))
            model.page(c, 'b', 4)
        with channels(engine, ir, grants(d)) as (c, _, _):
            for name in ('b', 'a'):
                model.page(c, name, 131072)
                model.page(c, name, 1)
            c.expect('resume a 1 131073', ['reject'])
    print('frozen ends', model.ends, 'confirmed', model.positions)
