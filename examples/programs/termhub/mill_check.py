"""An unchanged Build Mill, two PTYs and a binary join verified off the wire."""
from pathlib import Path
import subprocess as sp
import tempfile

from check import HERE, TARGET, COMPILER, compile_ir, events, program
from pty_check import Child, encoded, export

MILL = '760d8633fa37e709013dcda71631b80b958cdd6f'


def buildmill(directory):
    with tempfile.TemporaryFile(dir=directory) as archive:
        sp.run(['git', 'archive', MILL, 'examples/programs/buildmill', 'LICENSE', 'NOTICE'],
               stdout=archive, check=True, timeout=15)
        archive.seek(0)
        sp.run(['tar', '-xf', '-', '-C', directory], stdin=archive, check=True, timeout=15)
    return compile_ir(directory/'examples/programs/buildmill/main.vva', 'mill')


def trigger(c, job, serial, generation, action, left, command='mill'):
    prefix = f'build {job.gen} {serial}'
    size = len(b'build all\nall joined join 00ff left right\n')
    c.expect(command, [f'queued {prefix} 0 {size}'])
    c.expect('flush', [])
    events(c, f'committed {prefix} {size+8}')
    remaining = len(b'BUILT\r\n')
    while remaining:
        n, text = job.frame(c)
        assert 0 < n <= remaining
        remaining -= n
    assert encoded('BUILT') in text
    work = job.work/'work'
    selector = (work/'current').read_bytes()
    assert selector == bytes([generation])
    published = work/f'files{selector[0]}'
    assert sorted(p.name for p in published.iterdir()) == ['joined']
    artifact = published/'joined'
    assert artifact.read_bytes() == left + b'\0\xffright\x80'
    expected = f'{action}\ngeneration {generation}\n'.encode()
    assert (job.work/'trace').read_bytes() == expected
    return artifact.stat().st_ino, artifact.stat().st_mtime_ns


def integration(engine, ir):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        base = Path(d)
        session, viewer = export(base)
        mill = buildmill(base)
        entry = [COMPILER, 'run', viewer, '--engine', engine, '--']
        with program(engine, ir) as (c, root):
            job = Child('build', root, session, entry, [HERE/'fixtures/mill_child.py',
                                                       COMPILER, engine, mill])
            (job.work/'work').mkdir()
            src = job.work/'src'
            src.mkdir()
            (src/'left').write_bytes(b'one')
            (src/'right').write_bytes(b'right\x80')
            with job, Child('test', root, session, entry) as test:
                job.attach(c, (4, 20))
                test.attach(c, (4, 20))
                c.expect('focus build', ['focus build'])
                trigger(c, job, 1, 1, 'run all cold', b'one')
                job.detach(c)
                (src/'left').write_bytes(b'two\x00')
                c.expect('focus test', ['focus test'])
                test.send(c, 2, 'size', 'SIZE4x20')
                job.attach(c, (4, 20))
                c.expect('back', ['focus build'])
                changed = trigger(c, job, 3, 2, 'run all inputs', b'two\x00')
                assert trigger(c, job, 4, 2, 'hit all exact', b'two\x00') == changed
                assert test.proc.exists()
                job.finish(c, 5, 0)
                c.expect('back', ['focus test'])
                test.finish(c, 6, 7)
    print('Build Mill generations 1 2 2, binary joins, exact hit, two PTY exits', flush=True)


def reattach(engine):
    from contextlib import ExitStack
    import os
    from sink_check import channels
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        base = Path(d)
        store = base/'store'
        store.mkdir()
        grant = ['--grant', f'store={store}']
        session, viewer = export(base)
        mill = buildmill(base)
        entry = [COMPILER, 'run', viewer, '--engine', engine, '--']
        request = b'build all\nall joined join 00ff left right\n'
        with ExitStack() as stack:
            with channels(engine, ir, grant, crash=True) as (c, _, root):
                c.expect('follow slow build 1 0', [])
                c.expect('focus build', ['focus build'])
                job = Child('build', base, session, entry, [HERE/'fixtures/mill_child.py',
                                                           COMPILER, engine, mill])
                (job.work/'work').mkdir()
                src = job.work/'src'
                src.mkdir()
                (src/'left').write_bytes(b'first\0')
                (src/'right').write_bytes(b'right\x80')
                stack.enter_context(job)
                os.link(base/'build', root/'build')
                job.attach(c, (2, 16))
                trigger(c, job, 1, 1, 'run all cold', b'first\0', 'buildonce 41')
                job.detach(c)
                pending = c.run('pull slow')
                assert pending[-1] == 'cursor slow build 2'
                assert (job.work/'requests').read_bytes() == request
            (src/'left').write_bytes(b'next\xff')
            with channels(engine, ir, grant) as (c, _, root):
                os.link(base/'build', root/'build')
                job.attach(c, (2, 16))
                c.expect('focus build', ['focus build'])
                c.expect('buildonce 41', ['reject'])
                c.expect('flush', [])
                trigger(c, job, 2, 2, 'run all inputs', b'next\xff', 'buildonce 42')
                job.finish(c, 3, 0)
                assert (job.work/'requests').read_bytes() == request*2
                c.expect('pull slow', pending)
                c.expect('confirm slow 1 2', [])
                c.expect('prior 1', ['prior 1 lost'])
                c.expect('join ci build', ['join ci build'])
                result, total = c.run('collect ci')
                assert result.startswith(f'result build 1 2 0 {job.count} ')
                assert total == 'collected ci 1 1'
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('collect ci', [result, total])
            c.expect('replay build', ['open build 3'])
            c.expect('focus build', ['focus build'])
            c.expect('buildonce 42', ['reject'])
            c.expect('buildonce 0', ['reject'])
            c.expect('flush', [])
    print('Build Mill tickets 41/42, exactly two manifests, slow reader replay and exit 0', flush=True)
