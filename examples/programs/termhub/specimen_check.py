"""Stage-local source comparisons with exact output and negative controls."""
from pathlib import Path
import subprocess as sp
import tempfile

from check import COMPILER, HERE, TARGET

FIX = HERE/'fixtures'


def run(engine, entry, expected, data=None):
    args = [COMPILER, 'run', entry, '--engine', engine, '--grant', 'out']
    if data is not None:
        args += ['--grant', 'input']
    proc = sp.run(args, input=data, capture_output=True, timeout=90)
    assert proc.returncode == 0 and proc.stdout == expected, (proc.stdout, proc.stderr)


def probe(engine, source, text, expected, reason, filename='probe.vva'):
    path = source.parent/filename
    assert path != source
    path.write_text(text)
    proc = sp.run([COMPILER, 'check', path], capture_output=True, timeout=90)
    if proc.returncode == 0 and expected is not None:
        run(engine, path, expected)
        print(filename, 'accepted', flush=True)
    else:
        err = proc.stderr.decode()
        print(err[:650], flush=True)
        assert proc.returncode == 1 and reason in err, err


def project(engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        source = Path(d)/'projection.vva'
        text = (FIX/source.name).read_text()
        source.write_text(text)
        expected = b'\0bcdaa'
        run(engine, source, expected)
        expr = 'row.iter().map(|i| &data[*i..*i+2]).collect()'
        start, stop = text.index('    let mut rows'), text.index('\n}')
        nested = text[:start] + '    plan.iter().map(|row| ' + expr[:-2] + '::<Vec<&[u8]>>()).collect()' + text[stop:]
        probe(engine, source, nested, expected, 'E_BORROW returned view differs', 'nested.vva')
        named = text.replace(expr, expr[:-2] + "::<Vec<&'a [u8]>>()")
        probe(engine, source, named, expected, 'E_UNSUPPORTED explicit named-region', 'named.vva')
        escape = text.replace('    let data', '    let rows = { let data').replace(
            'let rows = { let plan', 'let plan')
        probe(engine, source, escape, None, 'E_BORROW', 'escape.vva')
