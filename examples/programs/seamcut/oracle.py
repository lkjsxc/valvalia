"""Independent answers for small and large images."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def pgm(a):
    return f'P2\n{len(a[0])} {len(a)}\n255\n' + ''.join(f'{v}\n' for row in a for v in row)


def cases(stage):
    yield 'one', 'copy\n' + (HERE / 'fixtures/one.pgm').read_text(), pgm([[7]])
    yield 'spaces', 'copy\nP2#c\r2\v2\f255 000 42 # hi\r\n8\t255#end', pgm([[0, 42], [8, 255]])
    for tag, offset, s in [
        ('magic', 0, ''), ('magic', 1, ' P5'), ('magic', 0, 'P20'),
        ('side', 3, 'P2 0 1 255'), ('side', 5, 'P2 1 4097'),
        ('area', 8, 'P2 4096 65'), ('maximum', 7, 'P2 2 3 15'),
        ('missing', 9, 'P2 1 2 #x'), ('missing', 12, 'P2 1 2 255 1'),
        ('digit', 11, 'P2 1 1 255 -1'), ('digit', 13, 'P2 1 1 255 25x'),
        ('overflow', 22, 'P2 18446744073709551616'),
        ('sample', 11, 'P2 1 1 255 256'), ('extra', 13, 'P2 1 1 255 0 1'),
    ]:
        yield tag, 'copy\n' + s, f'error {tag} {offset}\n'
