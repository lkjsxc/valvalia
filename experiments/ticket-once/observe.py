"""Test-only instrumentation of real calls in already admitted IR."""
from reader import Unit


def instrument(ir):
    unit = Unit(ir)
    record = unit.names['record']
    lines = iter(ir.splitlines())
    result = []
    for line in lines:
        result.append(line)
        if not line.startswith('fn "'):
            continue
        name = line.split('"')[1]
        if name not in ('fresh', 'resumed', 'none'):
            continue
        fn = unit.functions[unit.names[name]]
        log = fn.names.index('log')
        local = len(fn.locals)
        body = []
        for row in lines:
            if row == 'endfn':
                break
            if row.startswith('local '):
                result.append(row)
                continue
            body.append(row)
            site, op, *args = row.split()
            if op != 'call':
                continue
            target = int(args[1])
            if target == unit.names['observed']:
                continue  # The predicate and its destructor write their own events.
            digit = {'range': 2, 'advance_cursor': 3, 'take': 4, 'next': 7}[unit.role(target)]
            result.extend(f'local "$" {t} let' for t in (fn.locals[log], 7, 0))
            body += [f'{site} read {local} copy {log}',
                     f'{site} int {local+1} {digit}',
                     f'{site} call {local+2} {record} {local} {local+1}',
                     f'{site} drop {local+2}']
            local += 3
        result.extend([*body, 'endfn'])
    return '\n'.join(result) + '\n'
