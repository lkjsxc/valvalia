"""Crash the publication of both transitions and retry an old acknowledgement."""
import fcntl
from pathlib import Path
import tempfile
import time

from byte_check import feed, members, receipt
from check import HERE, TARGET, TIMEOUT, compile_ir, record
from delivery_check import ledger
from journal_check import validate
from recovery_check import barriers
from sink_check import channels

OLD = receipt(4, 1, 2)
RETIRE = 'retireif docs 4'
REGISTER = 'register docs docs'


def grants(path):
    return ['--grant', f'store={path}']


def state(path, member):
    expected = dict(build=1, test=2, lint=3)
    if member:
        expected['docs'] = member
    assert members(path) == (max(4, member), expected)
    if member == 4:
        ledger(validate(path), 1, (1, 'a', 3, 0, 0, 0, 0, b''), offsets={'a': 2})
    else:
        ledger(validate(path), 1)


def resume(engine, ir, path, member):
    sealed = path/'sealed'
    state(sealed, member)
    with channels(engine, ir, grants(path)) as (c, _, _):
        c.expect('ackbytes a', [] if member == 4 else ['reject'], OLD)
        state(sealed, member)
        if member == 4:
            c.expect(RETIRE, ['retired docs 3'])
            state(sealed, 0)
        if member != 5:
            c.expect(REGISTER, ['registered docs 3'])
        state(sealed, 5)
        c.expect(RETIRE, ['reject'])
        c.expect('replay docs', ['open docs 2'])
        feed(c, 'docs', 2, [b'new!\n.\n'])
        c.expect('follow a docs 0 0', [])
        c.expect('ackbytes a', ['expired receipt'], OLD)
        c.expect('atbyte a', ['atbyte a 5 2 0'])
        ledger(validate(sealed), 2, (2, 'a', 3, 0, 0, 0, 0, b''), bounds={'a': (5, 2**64-1)})
        c.expect('ackbytes a', [], receipt(5, 2, 2))
        ledger(validate(sealed), 2, (2, 'a', 3, 0, 0, 0, 0, b''), bounds={'a': (5, 2**64-1)}, offsets={'a': 2})
    assert validate(sealed) == validate(path/'standby')


def interrupt(engine, instrumented, path, command, cut):
    with (path/'gate').open('wb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with channels(engine, instrumented, grants(path), crash=True) as (c, _, _):
            c.expect('atbyte a', ['atbyte a 4 1 2'] if command == RETIRE else ['reject'])
            before = validate(path/'sealed')
            (path/f'cut{cut}').hardlink_to(path/'gate')
            c.channel.sendall(record(command))
            deadline = time.monotonic()+TIMEOUT
            signal = path/'paused'
            while not signal.exists() or not signal.stat().st_size:
                assert time.monotonic() < deadline
                time.sleep(.01)
    after = validate(path/'sealed')
    assert validate(path/'standby') == before
    assert (after == before) == (cut < 2)
    return before, after


def retirement(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        instrumented = barriers(root)
        seed = root/'seed'
        seed.mkdir()
        with channels(engine, ir, grants(seed)) as (c, _, _):
            c.expect('replay docs', ['open docs 1'])
            feed(c, 'docs', 1, [b'old!\n.\n'])
            c.expect('close docs', ['closed docs 1'])
            c.expect('follow a docs 0 0', [])
            c.expect('ackbytes a', [], OLD)
            old = validate(seed/'sealed')
            c.expect(RETIRE, ['retired docs 3'])
            vacant = validate(seed/'sealed')
        for command, image, prior, following in [(RETIRE, old, 4, 0), (REGISTER, vacant, 0, 5)]:
            for cut in range(4):
                path = root/f'{prior}-{cut}'
                path.mkdir()
                (path/'sealed').write_bytes(image)
                before, after = interrupt(engine, instrumented, path, command, cut)
                # Kernel-visible rename survives process death. A separate
                # model drops the unsynced primary name and all pending data.
                resume(engine, ir, path, prior if cut < 2 else following)
                loss = path/'loss'
                loss.mkdir()
                (loss/'sealed').write_bytes(after if cut == 3 else before)
                (loss/'standby').write_bytes(before)
                resume(engine, ir, loss, following if cut == 3 else prior)
                print('interrupted', command, cut, 'retry isolated in both histories', flush=True)
        # Distinct filesystem error before any new primary can be published.
        fault = root/'fault'
        fault.mkdir()
        (fault/'sealed').write_bytes(old)
        with channels(engine, ir, grants(fault)) as (c, _, _):
            c.expect('atbyte a', ['atbyte a 4 1 2'])
            (fault/'pending').mkdir()
            c.channel.sendall(record(RETIRE))
            assert c.get() == 'store write 21'
        (fault/'pending').rmdir()
        resume(engine, ir, fault, 4)
    print('eight publisher kills, eight modeled losses, one failed create')
