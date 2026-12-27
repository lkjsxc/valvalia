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


def restart_page(engine, ir, path, model, wrong=False):
    with channels(engine, ir, grants(path)) as (c, _, _):
        # Fresh reader legitimately gets the sentinel on either implementation.
        c.expect('resume b 2 99', reply('docs', 4, model.data[4], 0, 99))
        expected = reply('docs', 4, b''.join(FIRST), 3, 99)
        got = c.run('resume a 1 99')
        if wrong:
            assert got == reply('docs', 4, model.data[4], 3, 99) and got != expected
            assert got[0][1] == expected[0][1] + TAIL
        else:
            assert got == expected
            model.verify()


def retry_export(engine):
    import fcntl
    import time
    from check import TIMEOUT, record
    from recovery_check import barriers

    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        seed = root/'seed'
        seed.mkdir()
        model = Exports(seed)
        with channels(engine, ir, grants(seed)) as (c, _, _):
            model.start(c)
        image = validate(seed/'sealed')
        scratch = root/'cut'
        scratch.mkdir()
        cut = barriers(scratch)
        # Block between primary rename and directory sync, then SIGKILL.
        with (seed/'gate').open('wb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with channels(engine, cut, grants(seed), crash=True) as (c, _, _):
                c.expect('atbyte a', ['atbyte a 4 1 3'])
                before = validate(seed/'sealed')
                (seed/'cut2').hardlink_to(seed/'gate')
                c.channel.sendall(record('ackbytes a', receipt(4, 1, 5)))
                deadline = time.monotonic()+TIMEOUT
                while not (seed/'paused').exists() or not (seed/'paused').stat().st_size:
                    assert time.monotonic() < deadline
                    time.sleep(.01)
        assert validate(seed/'standby') == before
        model.positions['a'] = 5
        model.verify()
        with channels(engine, ir, grants(seed)) as (c, _, _):
            c.expect('ackbytes a', [], receipt(4, 1, 5))
            model.page(c, 'a', 2)
            c.expect('replay docs', ['open docs 2'])
            feed(c, 'docs', 2, [b'late\n.\n']*7, 4)
            c.expect('resume a 1 4', [f'bytegap docs 7 {len(model.data[4])-len(TAIL)}'])
            model.verify()
            c.expect('close docs', ['closed docs 2'])
            c.expect('retireif docs 4', ['retired docs 3'])
            c.expect('register docs docs', ['registered docs 3'])
            c.expect('follow a docs 0 0', [])
            c.expect('resume a 1 4', ['expired receipt'])
            c.expect('ackbytes a', ['expired receipt'], receipt(4, 3, 0))
            c.expect('freeze a 3', ['frozen a 5 3 0 0'])
            c.expect('resume a 3 1', [('bytes docs 5 0', b'')])
        # Independent loss model discards the unsynced rename.
        model.positions['a'] = 3
        loss = root/'loss'
        loss.mkdir()
        model.path = loss
        (loss/'sealed').write_bytes(before)
        restart_page(engine, ir, loss, model)
        with channels(engine, ir, grants(loss)) as (c, _, _):
            c.expect('atbyte a', ['atbyte a 4 1 3'])
            (loss/'pending').mkdir()
            c.channel.sendall(record('ackbytes a', receipt(4, 1, 5)))
            assert c.get() == 'store write 21'
        (loss/'pending').rmdir()
        restart_page(engine, ir, loss, model)
        mutant = root/'mutant'
        mutant.mkdir()
        for source in HERE.glob('*.vva'):
            text = source.read_text()
            if source.name == 'cursors.vva':
                assert text.count('cursor.end = end;') == 1
                text = text.replace('cursor.end = end;', 'cursor.end = logs[i].bytes;')
            (mutant/source.name).write_text(text)
        wrong = compile_ir(mutant/'stored.vva', 'live-end')
        for program in (ir, wrong):
            (loss/'sealed').write_bytes(image)
            restart_page(engine, program, loss, model, program == wrong)
    print('rename cut, loss model, failed create, exact gap, stale ID and live-end sentinel')
