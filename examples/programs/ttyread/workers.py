"""Compare replay slots with one serial run, then vary the scheduling grant."""
import re
from itertools import product


def emit(tmp, call, compiler, flags, here):
    ir = tmp / 'worker.vvair'
    call([compiler, 'ir', here / 'main.vva', *flags, '-o', ir])
    pairs = {}
    name = ''
    for line in ir.read_text().splitlines():
        if line.startswith('fn "'):
            name = line.split('"')[1].split('<')[0]
        if re.fullmatch(r'@[^ ]+ par', line):
            pairs[name] = line
    for function in ('$std::task::spawn', '$std::slice::visit_chunks'):
        if function not in pairs:
            raise AssertionError((function, pairs))
    print('paired calls', pairs, flush=True)
    return ir


def scripts(fixture):
    for name in ('compare', 'deadlines', 'cuts', 'quiet'):
        yield fixture(name)
    yield ('compare line l cr start l l',
           'difference none\n' + 'profile l\nleft\nrecords\nedit\n' * 2)
    yield ('compare byte b keep 3 0 start b b 1 byte 13 1 read 4 1 read 1 8 advance',
           'difference none\n' +
           ('profile b\nafter 2 wait 2 1 4 minimum 3\nrefuse 3 busy\n'
            'after 3 wait 2 1 4 minimum 3\nafter 4 wait 2 1 4 minimum 3\n'
            'left 13@1\nwait 2 1 4 minimum 3\nbyte 1 13 queued\n') * 2)
    yield ('compare line l keep start l l 0 byte 65 0 byte 127 0 byte 66 0 byte 21 '
           '0 byte 13 0 byte 10 0 byte 4 0 read 1 0 read 3 0 read 5 0 back',
           'difference none\n' +
           ('profile l\nread 8 0 0 line 13@5\nread 9 0 0 line 10@6\n'
            'read 10 0 0 record\nrefuse 11 no-previous\nleft\nrecords\nedit\n'
            'byte 1 65 erased 2\nbyte 2 127 control\nbyte 3 66 erased 4\n'
            'byte 4 21 control\nbyte 5 13 returned 8\nbyte 6 10 returned 9\n'
            'byte 7 4 control\n') * 2)
    yield ('compare byte f cr 0 1 start f f 0 read 1 1 read 1 2 byte 13 2 read 1',
           'difference none\n' +
           ('profile f\nafter 1 wait 1 0 1 first by 1\nread 1 0 1 expiry\n'
            'after 2 wait 2 1 1 first by 2\nread 2 1 2 expiry\n'
            'read 4 2 2 first 10@3\nleft\nbyte 3 10 returned 4\n') * 2)
    # Unknown profile. The two plan fields and two limits shift its token.
    yield ('compare line l cr start l l 0 select x', 'error 10 unknown\n')


def cases(serial, fixture):
    for slots, order in product(range(1, 5), ('forward', 'reverse')):
        for arg, expected in serial:
            # Put three quiet publications between each command of a timed
            # read, including just before expiry. Also span multi-command jobs.
            width, quiet = (1, 3) if 'byte gap' in arg else (1 if order == 'reverse' else 3, 0)
            prefix = f'parallel {slots} {order} {width} {quiet}'
            yield (arg.replace('compare', prefix, 1),
                   expected.replace('error 10 unknown', 'error 14 unknown'))
        arg, out = fixture('rounds')
        if slots == 4:
            yield arg.replace('reverse', order), out
    yield fixture("spans")
    for arg, token, why in [
        ('parallel 0', 2, 'slots'), ('rounds 5', 2, 'range'),
        ('parallel 1 unordered', 3, 'delivery'),
        ('parallel 2 forward 0', 4, 'width'),
        ('parallel 2 reverse 513', 4, 'range'),
        ('rounds 2 reverse 1 9', 5, 'range'),
    ]:
        yield arg, f'error {token} {why}\n'


def verify(engine, rust, tmp, call, compare, fixture, compiler, flags, grants, here):
    serial = list(scripts(fixture))
    parallel = list(cases(serial, fixture))
    assert len(serial) == 9 and len(parallel) == 81
    compare([rust], [*serial, *parallel])
    ir = emit(tmp, call, compiler, flags, here)
    cmd = [compiler, 'run', ir, *flags, '--engine', engine, *grants]
    compare([*cmd, '--'], serial)
    for grant in (1, 2, 4):
        compare([*cmd, '--grant', f'threads={grant}', '--'], parallel)
        print(f'{engine} threads={grant} slots=1..4 both deliveries {len(parallel)}/'
              f'{len(parallel)} matched including errors', flush=True)
    print('complete 9 serial and 243 scheduled responses with Rust')
    return len(serial) + 3 * len(parallel)


def damaged(engine, tmp, compare, compiler, flags, grants, here):
    """Disturb one reply after joining, leaving the owner and fixtures intact."""
    import shutil
    root = tmp / 'disturb'
    root.mkdir()
    for src in here.glob('*.vva'):
        shutil.copy(src, root)
    owner = root / 'parallel.vva'
    text = owner.read_text()
    site = '        let replies = match accept::collect('
    assert text.count(site) == 1
    # Each input is two commands. All widths below describe one full batch.
    variants = [
        ('answers[0].ticket.round.run = 0;', 'reject 1 run'),
        ('answers[0].ticket.round.batch = 0;', 'reject 1 batch'),
        ('answers[0].ticket.round.position = 1;', 'reject 1 position'),
        ('answers[0].ticket.round.count = 1;', 'reject 1 length'),
        ('answers[0].ticket.slot = 4;', 'reject 1 slot'),
        ('answers[0].ticket.slot = 1;', 'reject 1 duplicate'),
        ('answers[0].steps[1].command = 1;', 'reject 1 command'),
        ('answers[0].steps.truncate(1);', 'reject 1 length'),
        ('answers.truncate(1);', 'reject 1 missing'),
        ('answers[0].next.pending = None;', 'mismatch 1 0 2 pending'),
        ('answers[0].steps[1].changes.clear();', 'mismatch 1 0 2 missing-arrival'),
        ('answers[0].steps[1].changes[0].byte.origin = 1;', 'mismatch 1 0 2 input-value'),
        ('answers[0].steps[1].pending = None;', 'mismatch 1 0 2 read-or-refusal'),
        ('answers[0].next.queue.take(1);', 'mismatch 1 0 2 unaccounted-byte'),
    ]
    injected = '        let mut answers = answers;\n        match script.plan.width {\n'
    for i, (change, _) in enumerate(variants, start=2):
        injected += f'            {i} => {{ {change} }}\n'
    injected += '            _ => {}\n        }\n'
    owner.write_text(text.replace(site, injected + site))
    ok = ('difference none\n' + (
          'profile b\nafter 1 wait 1 0 3 minimum 3\nafter 2 wait 1 0 3 minimum 3 by 4\n'
          'left 65@2\nwait 1 0 3 minimum 3 by 4\nbyte 2 65 queued\n') * 2)
    cases = []
    for slots in (2, 4):
        for num, (_, expected) in enumerate([*variants, ('', ok.rstrip())], start=2):
            arg = f'parallel {slots} reverse {num} 0 byte b keep 3 3 start b b 0 read 3 1 byte 65'
            cases.append((arg, expected + '\n'))
    compare([compiler, 'run', root / 'main.vva', *flags, '--engine', engine, *grants,
             '--grant', 'threads=4', '--'], cases)
    print(f'complete {len(cases)}/{len(cases)} damaged reply checks including both intact controls')
