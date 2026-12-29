"""One invocation per scene and edit policy. Include the complete archive."""
from time import perf_counter
import oracle


def cases():
    for name in ('flat', 'stripe', 'center'):
        a = [[7]*32 for _ in range(24)]
        mask = None
        if name == 'stripe':
            for i, row in enumerate(a):
                row[i:i+3] = [223]*3
        if name == 'center':
            mask = [[0]*32 for _ in a]
            for y in range(7, 17):
                a[y][11:21] = [200]*10
                mask[y][11:21] = [255]*10
        data = ('+\n' if mask else '\n') + oracle.pgm(a) + (oracle.pgm(mask) if mask else '')
        for mode in ('full', 'local'):
            answer = oracle.edit(a, mask, '24', 'measure-'+mode)
            yield name+'-'+mode, (f'measure {mode} 24'+data).encode(), answer.encode()


def measure(engine, program, model, work, run, compare):
    count = 0
    for name, data, answer in cases():
        expected = work / (name+'.expected')
        expected.write_bytes(answer)
        for label, cmd in [('rust', [model]), (engine, program)]:
            start = perf_counter()
            result = run(cmd, data)
            elapsed = perf_counter()-start
            compare(label, [name], expected.read_bytes(), result)
            print('speed', label, name, f'{elapsed:.6f}', result.splitlines()[0].decode(),
                  len(result), flush=True)
        count += 1
    if count != 6:
        raise ValueError('incomplete timing set')
