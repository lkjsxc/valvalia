"""Time two lookup and two retention strategies after checking full reports."""
import platform
import subprocess
import sys

from check import HERE, WORK, command


def fold(hits):
    total = 0
    for start, end, low, high, master, slot in hits:
        value = start + end*3 + low*7 + high*11 + master*13 + slot*17
        total = (131*total + value) % 1000000007
    return total


def targets():
    for name in ['fragments', 'long']:
        if name == 'fragments':
            # Slots 1,3,...,61 are left outputs. Slot 62 is the final right.
            rows = [(0, 1, i, i+1, 0, min(2*i+1, 62)) for i in range(32)]
            probes = rows
            pages = rows
            size = 16 + 25*63 + 82*32
        else:
            n = 10**12
            probes = [(n-2, n, n-2, n, i, i) for i in range(32)]
            pages = [(0,n,0,n,0,0)]
            size = 32*(16+25+82)
        for mode in ['scan', 'index']:
            yield f'{name} {mode} 64 {2048 if mode == "scan" else 64} 0 0 {fold(probes*2)}'
        for mode in ['copy', 'share']:
            retained = size*(2 if mode == 'copy' else 1)
            yield f'{name} {mode} 4 {len(pages)*8} {retained} {8*((len(pages)+3)//4)} {fold(pages*8)}'


def run(engine):
    cmd = command(engine)
    if engine == 'rust':
        cmd = [str(WORK / 'bench')]
    else:
        cmd[2] = str(HERE / 'bench.vva')
        cmd[cmd.index('input')] = 'clock'
    expected = list(targets())
    matched = 0
    status = 'failed report'
    try:
        rows = subprocess.check_output(cmd, timeout=120).decode().splitlines()
        for actual, want in zip(rows, expected, strict=True):
            prefix, elapsed = actual.rsplit(' ', 1)
            if prefix != want or int(elapsed) <= 0:
                raise ValueError((actual, want))
            matched += 1
        print(platform.node(), platform.machine(), 'workload mode rounds visited bytes pages fold ns')
        print(*rows, sep='\n')
        status = 'complete'
    finally:
        print(f'{engine} speed expected 8 completed {matched} missing {8-matched} results {matched} {status}')


if __name__ == '__main__':
    run(sys.argv[1])
