"""Expand a small, line-oriented request language to a private candidate."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Claim:
    name: str
    predicate: str | None
    context: str | None = None


def expand(source):
    lines = iter(source.splitlines())
    out, claims = [], []
    for line in lines:
        if not line.startswith(('#[derive_test_once', '#[check_test_once', '#[check_filter_once')):
            out.append(line)
            continue
        header = next(lines, '')
        name = re.match(r'fn (\w+)\(', header)
        if not name:
            raise ValueError(f'missing function after {line}')
        name = name[1]
        out.extend(['', header])
        check = re.fullmatch(r'#\[check_test_once\((\w+)\)\]', line)
        if check or line == '#[check_filter_once]':
            claims.append(Claim(name, check[1] if check else None))
            continue
        if line != '#[derive_test_once]' or not header.startswith(f'fn {name}(t: '):
            raise ValueError(f'unsupported request on {name}')
        stmt = ''
        for stmt in lines:
            if '.test_once(' in stmt or stmt == '}':
                break
            out.append(stmt)
        expr = re.fullmatch(r'    (.+)\.test_once\(t, (\w+)(?:, (\w+))?\)', stmt)
        if not expr or next(lines, '') != '}':
            raise ValueError(f'{name} requires an immediate terminal test')
        pipeline, predicate, context = expr.groups()
        claims.append(Claim(name, predicate, context))
        args = ', ' + context if context else ''
        out.append(f'''    let mut stage = {pipeline};
    match stage.next() {{
        None => Err(t),
        Some(x) => {{
            let hit = {predicate}(x, t{args});
            assert!(matches!(stage.next(), None));
            Ok(hit)
        }}
    }}
}}''')
    if not claims or len(set(c.name for c in claims)) != len(claims):
        raise ValueError('expected unique requests')
    return '\n'.join(out) + '\n', claims
