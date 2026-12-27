"""One writer per private store. The lock does not own viewer sessions."""
from pathlib import Path
import tempfile

from check import HERE, TARGET, compile_ir, snapshot
from delivery_check import Reader, item, publish
from journal_check import validate, decode_range
from sink_check import channels


def contention(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        grant = ['--grant', f'store={d}']
        path = Path(d)/'sealed'
        lock = Path(d)/'writer'
        reader = Reader('listener', 1, 0)
        with channels(engine, ir, grant, crash=True) as (owner, _, _):
            owner.expect('replay docs', ['open docs 1'])
            publish(owner, 1, 2)
            reader.start(owner)
            reader.pull(owner, 2)
            before = validate(path)
            inode = lock.stat().st_ino
            with channels(engine, ir, grant) as (loser, _, _):
                assert loser.get() == 'store lock 11'
            assert validate(path) == before and lock.stat().st_ino == inode
            reader.confirm(owner)
            publish(owner, 3, 3)
            reader.pull(owner, 3)
        with channels(engine, ir, grant) as (successor, _, _):
            successor.expect('epoch', ['epoch 2 0'])
            reader.pull(successor, 3)
            reader.confirm(successor)
            successor.expect('replay docs', ['open docs 2'])
            text = b'takeover\n.\n'
            successor.expect('feed docs', [('frame docs 2 4 9', text)], snapshot(9, text))
            [(head, data)] = successor.run('range docs 1 4')
            assert head == 'range docs 1 0'
            assert decode_range(data) == [
                *(('frame', i, 1, i, item(i)[1]) for i in range(1, 4)),
                ('frame', 4, 2, 9, text)]
        assert lock.stat().st_ino == inode
    print('writer refused 11, interrupted owner, stable inode and one history after takeover', flush=True)
