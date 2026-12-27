"""One writer per private store. The lock does not own viewer sessions."""
from pathlib import Path
import tempfile

from check import HERE, TARGET, compile_ir, snapshot
from delivery_check import Reader, item, publish, ledger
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


def barriers(scratch):
    """Compile the same publisher with a blocking rendezvous after each operation."""
    for source in HERE.glob('*.vva'):
        text = source.read_text()
        if source.name == 'segment.vva':
            for i, site in enumerate(('f.write_all(&(!n).to_le_bytes())?;', 'f.sync()?;',
                                      'root.rename("pending", name)?;', 'root.sync()?;')):
                assert text.count(site) == 1
                text = text.replace(site, site + f'''
        if let Ok(mut barrier) = root.open_regular("cut{i}") {{
            let mut signal = root.create("paused")?;
            signal.write_all(b"x")?;
            barrier.lock_wait()?;
        }}''')
        (scratch/source.name).write_text(text)
    return compile_ir(scratch/'stored.vva', 'barriers')


def check_reopen(engine, ir, path, ack):
    grant = ['--grant', f'store={path}']
    with channels(engine, ir, grant) as (c, _, _):
        c.expect('position a', [f'position a 1 {ack} {ack} {7 if ack == 6 else 0}'])
        ledger(validate(path/'sealed'), 2,
               (1, 'a', 3, ack, 7 if ack == 6 else 0, ack, 6, b''),
               (2, 'lost', 3, 0, 2, 0, 99, b''))
        c.expect('pull a', [item(ack+1), f'cursor a docs {ack+1}'])
        c.expect('position lost', ['position lost 2 0 0 2'])
        c.expect('pull lost', ['gap docs frame 1 2', 'cursor lost docs 2'])
    assert validate(path/'sealed') == validate(path/'standby')


def cuts(engine):
    import fcntl
    import time
    from check import record, TIMEOUT
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as directory:
        base = Path(directory)
        instrumented = barriers(base)
        seed = base/'seed'
        seed.mkdir()
        with channels(engine, ir, ['--grant', f'store={seed}']) as (c, _, _):
            c.expect('replay docs', ['open docs 1'])
            publish(c, 1, 10)
            c.expect('follow a docs 6 5', [])
            c.expect('pull a', [item(6), 'cursor a docs 6'])
            c.expect('confirm a 1 6', [])
            c.expect('pull a', [item(7), 'cursor a docs 7'])
            c.expect('follow lost docs 99 0', [])
            c.expect('pull lost', ['gap docs frame 1 2', 'cursor lost docs 2'])
        initial = validate(seed/'sealed')
        assert initial == validate(seed/'standby')
        for i in range(4):
            path = base/str(i)
            path.mkdir()
            (path/'sealed').write_bytes(initial)
            grant = ['--grant', f'store={path}']
            # Hold flock through process death. The publisher cannot pass
            # the selected edge even if the controller is descheduled.
            with (base/'gate').open('wb') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                with channels(engine, instrumented, grant, crash=True) as (c, _, _):
                    c.expect('position a', ['position a 1 6 6 7'])
                    before = validate(path/'sealed')
                    assert before == validate(path/'standby')
                    (path/f'cut{i}').hardlink_to(base/'gate')
                    c.channel.sendall(record('confirm a 1 7'))
                    stop = time.monotonic()+TIMEOUT
                    while not (path/'paused').exists() or not (path/'paused').stat().st_size:
                        assert time.monotonic() < stop
                        time.sleep(.01)
            primary = validate(path/'sealed')
            assert validate(path/'standby') == before
            assert (primary == before) == (i < 2)
            if i == 0:
                assert (path/'pending').stat().st_size == 12
            elif i == 1:
                assert validate(path/'pending') != before
            else:
                assert not (path/'pending').exists()
            # Real process death retains kernel-visible renames.
            check_reopen(engine, ir, path, 6 if i < 2 else 7)

            # Independent loss projection discards all unsynced changes.
            # At rename the other possible outcome is covered above.
            projected = base/f'loss{i}'
            projected.mkdir()
            (projected/'standby').write_bytes(before)
            (projected/'sealed').write_bytes(primary if i == 3 else before)
            check_reopen(engine, ir, projected, 7 if i == 3 else 6)

        # A missing primary can use only a checked standby. A complete
        # but unrelated pending file is never a source of truth.
        (seed/'sealed').unlink()
        (seed/'pending').write_bytes(primary)
        (seed/'unexpected').write_bytes(primary)
        check_reopen(engine, ir, seed, 6)
        assert (seed/'unexpected').read_bytes() == primary
        (seed/'sealed').unlink()
        (seed/'standby').write_bytes(initial[:-1])
        with channels(engine, ir, ['--grant', f'store={seed}']) as (c, _, _):
            assert c.get() == 'store read 22'
        assert not (seed/'sealed').exists()
    print('4 blocked publisher kills, 4 loss projections, checked fallback and torn refusal', flush=True)
