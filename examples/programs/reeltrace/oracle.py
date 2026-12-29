"""Independent tiny shop, with one signed token per printed label."""
from pathlib import Path

FIXTURES = Path(__file__).with_name('fixtures')


def name(s):
    if not 1 <= len(s) <= 16 or not s.replace('_', 'a').isalnum():
        raise ValueError('name')
    return s


def number(s):
    if not s.isdigit() or len(s.lstrip('0')) > 13 or int(s.lstrip('0') or '0') > 10**12:
        raise ValueError('number')
    return int(s.lstrip('0') or '0')


class Shop:
    def __init__(self):
        self.masters = {}
        self.revision = 0

    def execute(self, line, words):
        match words:
            case ['new', raw, n]:
                key = name(raw)
                length = number(n)
                if not length:
                    raise ValueError('length')
                if key in self.masters:
                    raise ValueError('used')
                if len(self.masters) >= 128:
                    raise ValueError('runs')
                self.masters[key] = length
            case ['?master', raw]:
                key = name(raw)
                if key not in self.masters:
                    raise ValueError('unknown')
                return f'master {key} {self.masters[key]}'
            case _:
                raise ValueError('syntax')
        self.revision += 1
        return f'ok {self.revision}'


def expected(log):
    shop = Shop()
    rows = log.splitlines()
    if rows and rows[0] == '+':
        rows.pop(0)
    results = []
    commands = queries = 0
    for line, row in enumerate(rows, 1):
        if row.strip().startswith('?'):
            queries += 1
        else:
            commands += 1
        if queries > 2048 or commands > 256:
            results.append(f'{line} error records')
            break
        try:
            answer = shop.execute(line, row.split())
        except ValueError as error:
            answer = f'error {error}'
        results.append(f'{line} {answer}')
    return '\n'.join(results) + '\n.\n'


def fixture(stem):
    return (FIXTURES / f'{stem}.txt').read_text().removesuffix('.\n')


def logs(stage):
    yield fixture('manifest')
    yield '+\n' + fixture('manifest')
    yield 'new A 1000000000000\n?master A\n\nnew B -1\n'
