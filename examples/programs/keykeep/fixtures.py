"""Packets split the simulated clients' streams without modifying their bytes."""
import struct


def packet(client, data=b''):
    return struct.pack('>BI', client, len(data)) + data


def frame(*args):
    def bulk(value):
        b = value if isinstance(value, bytes) else str(value).encode()
        return b'$%d\r\n' % len(b) + b + b'\r\n'
    return b'*%d\r\n' % len(args) + b''.join(map(bulk, args))


def commands(*rows, client=1):
    return packet(client, b''.join(frame(*row) for row in rows)) + packet(client)


def splits():
    streams = [
        (0, b'+OK\r\n-ERR no\r\n:-9223372036854775808\r\n'),
        (0, b'$-1\r\n$0\r\n\r\n$4\r\n\x00\xff\r\n\r\n'),
        (0, b'*-1\r\n*3\r\n*0\r\n:2\r\n' + frame('GET', 'x')),
        (0, b'+a\r\n$3\r\nabcX\n'),
        (0, b':19\r\n*2\r\n+abc\r\n$9\r\ncut'),
        (0, b'$1q\r\n'),
        (9, b'  GET  key\r\n' + frame('SET', b'\r\n', b'\0')),
        (9, frame('INCR', 'a') + b'*2\r\n+wrong\r\n'),
    ]
    for channel, stream in streams:
        for i in range(len(stream) + 1):
            yield (b''.join(packet(channel, piece) for piece in (stream[:i], stream[i:]) if piece)
                   + packet(channel))


def cases(through):
    yield 'splits', b''.join(splits())
