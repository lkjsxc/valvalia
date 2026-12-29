"""A picture-only comparison would miss this incorrect predecessor."""
import shutil

import oracle


def verify(command, work, run, compare, baseline):
    name, packet, expected = next(oracle.strip_cases())
    data = packet.encode()
    expected = expected.encode()
    compare('baseline', [name], expected, baseline)
    scratch = work / 'changed'
    shutil.copytree(oracle.HERE, scratch)
    path = scratch / 'strip.vva'
    source = path.read_text()
    marker = 'if x == start {'
    assert source.count(marker) == 1
    path.write_text(source.replace(marker, 'if x == start && x != 1 {'))
    wrong = command.copy()
    wrong[2] = scratch / 'main.vva'
    got = run(wrong, data)
    try:
        compare('changed', [name], expected, got)
    except ValueError as failure:
        print(f'expected failure {failure}')
    else:
        raise ValueError('lost predecessor undetected')
    # Only the accumulated table, sum, top coordinate and surviving
    # coordinate may differ. All exported sample bytes must still agree.
    changed = expected.replace(b'3/0 1/0 2/1', b'3/0 2/1 2/1')
    changed = changed.replace(b'5/1 3/1 2/1', b'6/1 4/1 3/1')
    # Moving from the edge to the interior refreshes one extra cost.
    changed = changed.replace(b"grid V 2 3 4", b"grid V 2 3 5").replace(b"work 13", b"work 14")
    changed = changed.replace(b'cut 3 3 2', b'cut 3 3 3')
    changed = changed.replace(b'drop 0 0 0', b'drop 1 1 0')
    changed = changed.replace(b'keep 1 0 0', b'keep 0 0 0')
    compare('specific mutation', [name], changed, got)
    print('baseline 0,1,2 cost 2, changed 1,1,2 cost 3, same PGM, different origins')
