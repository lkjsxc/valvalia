from contextlib import ExitStack
import os
from pathlib import Path
import tempfile

from check import COMPILER, HERE, TARGET, compile_ir, packet
from journal_check import validate
from pty_check import Child, export, encoded
from sink_check import channels


def restart(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        base = Path(d)
        store = base/'journal'
        store.mkdir()
        grant = ['--grant', f'store={store}']
        session, viewer = export(base)
        entry = [COMPILER, 'run', viewer, '--engine', engine, '--']
        with ExitStack() as stack:
            with channels(engine, ir, grant, crash=True) as (c, _, root):
                c.expect('epoch', ['epoch 1 0'])
                c.expect('join build build', ['join build build'])
                # Establish both final receipt states before starting the
                # pinned viewer's 30-second clock. Keep the third pending.
                c.expect('replay test', ['open test 1'])
                c.expect('focus test', ['focus test'])
                for i in (1, 2):
                    c.expect('send', [f'queued test 1 {i} 0 1'], b'Y')
                    c.expect('flush', [('tx test 1', packet(0, b'Y')), f'committed test 1 {i} 9'])
                c.expect('ack 1', [])
                c.expect('close test', ['closed test 1'])
                c.expect('focus build', ['focus build'])
                job = stack.enter_context(Child('build', base, session, entry))
                os.link(base/'build', root/'build')
                initial = job.attach(c, (2, 16))
                old = [('frame build 1 1 0', initial)]
                c.expect('send', ['queued build 1 3 0 19'], b'PRIVATE_KEYSTROKES\n')
                c.expect('ack 3', ['reject'])
                job.detach(c)
                validate(store/'sealed')
            job.away()
            with channels(engine, ir, grant) as (c, _, root):
                os.link(base/'build', root/'build')
                c.expect('last build', old)
                image = job.attach(c, (2, 16))
                assert encoded(f'AWAY{job.pid}') in image
                c.expect('token 9', ['stale 9'])
                c.expect('token 17', ['token 17 build'])
                c.expect('flush', [])
                c.expect('focus build', ['focus build'])
                job.send(c, 4, 'resume', f'RESUMED{job.pid}')
                job.finish(c, 5, 0)
                hits = c.run('find build', f'RESUMED{job.pid}'.encode())
                assert any(isinstance(x, str) and x.startswith('hit ') for x in hits)
                c.expect('epoch', ['epoch 2 3'])
                c.expect('members build', ['member build build 0'])
                for i, state in enumerate(('acknowledged', 'lost', 'abandoned'), 1):
                    c.expect(f'prior {i}', [f'prior {i} {state}'])
                validate(store/'sealed')
    print('replacement hub epoch 2, stale token, acknowledged/lost/abandoned, same PID and one reap', flush=True)
