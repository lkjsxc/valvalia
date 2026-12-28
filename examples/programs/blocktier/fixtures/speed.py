"""Time cache operations only. Validate results separately from timings."""


def measure(run, compare, compiler, source, engine, script, expected):
    result = run([compiler, 'run', source, '--entry', 'benchmark',
                  '--engine', engine, '--grant', 'input', '--grant', 'clock',
                  '--grant', 'out'], script, timeout=290)
    lines = result.splitlines(keepends=True)
    timing = [line.split() for line in lines if line.startswith(b'timing ')]
    compare('benchmark', b''.join(line for line in lines if not line.startswith(b'timing ')),
            expected)
    if [t[1] for t in timing] != [b'0', b'1', b'2', b'3', b'total']:
        raise SystemExit('incomplete timing')
    phases = [int(t[2]) for t in timing[:-1]]
    if sum(phases) != int(timing[-1][2]) or int(timing[-1][3]) != 20000:
        raise SystemExit('incomplete operations')
    print(engine, '20000 mixed ns', phases, 'total', sum(phases),
          'trace bytes', [int(t[3]) for t in timing[:-1]], flush=True)
