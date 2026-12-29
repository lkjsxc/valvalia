"""Pin both sides of the restart mistake and its same-tick control."""
import shutil
import sys
from check import V, HERE, FLAGS, GRANTS, TARGET, Path, tempfile, fixture, call


def verify(engine, tmp):
    for src in HERE.glob('*.vva'):
        shutil.copy(src, tmp)
    request = tmp / 'request.vva'
    before = 'if self.target > 0 && timeout > 0 {'
    original = request.read_text()
    assert original.count(before) == 1
    request.write_text(original.replace(before, 'if self.target > 0 && timeout > 0 && self.deadline.is_none() {'))
    script, expected = fixture('restart')
    control, same = fixture('control')
    exact = 'read 1 0 4 expiry 65@2 66@3\nleft 67@4\n'
    for src in (HERE, tmp):
        command = [V, 'run', src / 'main.vva', *FLAGS, '--engine', engine, *GRANTS, '--']
        result = call([*command, script, control]).decode()
        passed = result == expected + '.\n' + same + '.\n'
        assert passed == (src == HERE), result
        if not passed:
            assert result == exact + '.\n' + same + '.\n', result
        print(engine, 'original' if passed else 'mutant rejected', result, sep='\n')
    print(f'complete {engine} 4/4 restart observations')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        verify(sys.argv[1], Path(tmp))
