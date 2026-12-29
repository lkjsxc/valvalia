"""One timing interval per shape and chunk size, counters independently predicted."""
import base64
import quopri
import subprocess


def workloads(frame, mixed, encoded, nl):
    inputs = bytearray()
    checks = {}
    shapes = {"small": [1]*18, "large": [18], "uneven": [1, 2, 14, 1]}
    for transfer, unit in [(b"base64", b"QUJD"*63 + nl*2),
                           (b"quoted-printable", b"=41"*84 + b"xy"+nl)]:
        assert len(unit) == 256
        decode = base64.b64decode if transfer == b"base64" else quopri.decodestring
        for shape, counts in shapes.items():
            bodies = [unit*n for n in counts]
            mail = mixed() + b"".join(b"--b"+nl+encoded(transfer)+body+nl
                                     for body in bodies) + b"--b--"
            label = transfer.decode()+"-"+shape
            inputs.extend(frame(label, mail))
            plain = b"".join(decode(b) for b in bodies)
            digest = 0
            for b in plain:
                digest = (digest*131+b) % 1000000007
            for budget in (65536, 64, 4096):
                batches = sum((len(b)+budget-1)//budget for b in bodies)
                leaves = len(bodies)
                # Every 64-byte interval here completes at least one token.
                checks[label, budget] = (4608, len(plain), batches+leaves, batches,
                                         0, leaves, len(plain), digest)
    return bytes(inputs), checks


def measure(argv, engine, inputs, expected):
    result = subprocess.run(argv, input=inputs, stdout=subprocess.PIPE,
                            check=True, timeout=360)
    seen = set()
    for line in result.stdout.decode().splitlines():
        label, size, *values = line.split()
        key = (label, int(size))
        assert key not in seen and key in expected, line
        seen.add(key)
        counters = tuple(map(int, values[:-1]))
        assert counters == expected[key], (line, expected[key])
        assert int(values[-1]) > 0
        print("TIME", engine, line, flush=True)
    assert seen == set(expected)
