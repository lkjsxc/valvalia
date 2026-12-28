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
    if through >= 2:
        lo, hi = -(2 ** 63), 2 ** 63 - 1
        yield 'strings', commands(
            ('GET', 'no'), ('APPEND', 's', b'\xff\0'), ('APPEND', 's', b'\r\n'),
            ('GET', 's'), ('INCR', 's'), ('SET', 's', b''), ('GET', 's'),
            ('INCR', 'n'), ('DECR', 'n'), ('INCRBY', 'n', hi), ('INCR', 'n'),
            ('GET', 'n'), ('SET', 'n', lo), ('DECR', 'n'), ('GET', 'n'),
            ('DECRBY', 'n', lo), ('INCRBY', 'n', hi+1), ('INCRBY', 'n', lo-1),
            ('INCRBY', 'n', '-'), ('INCRBY', 'n', '+1'), ('GET', 'n'))
        yield 'interleave', (packet(1, b'SET two ') + packet(2, b'GET two\r\n')
                             + packet(1, b'ok\r\n') + packet(2, b'GET two\r\n'))
    if through >= 3:
        yield 'clock', commands(
            ('TIME', 10), ('SET', 'a', '0'), ('SET', 'b', '1'), ('SET', 'c', '2'),
            ('EXPIRE', 'a', 3), ('EXPIRE', 'b', 4), ('EXPIRE', 'c', 2),
            ('TIME', 11), ('INCR', 'b'), ('TTL', 'b'), ('TIME', 8), ('TTL', 'a'),
            ('TIME', 13), ('GET', 'a'), ('GET', 'b'), ('TIME', 14), ('SWEEP',),
            ('TRACE',), ('TRACE',), ('TIME', -1), ('TIME', 0), ('TTL', 'a'),
            ('SET', 'c', 'x'), ('EXPIRE', 'c', 1), ('SET', 'c', 'y'), ('TTL', 'c'),
            ('EXPIRE', 'c', 0), ('DEL', 'c'), ('EXPIRE', 'c', 1),
            ('TIME', 1), ('EXPIRE', 'n', 2**63 - 1), ('TTL', 'n'))
    if through >= 4:
        yield 'lists', commands(
            ('LPOP', 'L'), ('RPUSH', 'L', 'c'), ('LPUSH', 'L', 'b'), ('LPUSH', 'L', 'a'),
            ('RPUSH', 'L', b'\0d'), ('LRANGE', 'L', -4, -1), ('LRANGE', 'L', 0, -5),
            ('LRANGE', 'L', -(2**63), 2**63-1), ('LRANGE', 'L', 3, 1),
            ('LTRIM', 'L', 1, -2), ('LRANGE', 'L', 0, 42), ('EXPIRE', 'L', 9),
            ('RPOP', 'L'), ('LPOP', 'L'), ('RPOP', 'L'), ('TTL', 'L'),
            ('LPUSH', 'L', 'empty'), ('LTRIM', 'L', 2, 0), ('GET', 'L'),
            ('LRANGE', 'n', 0, 1), ('LTRIM', 'x', 'bad', 0))
    if through >= 5:
        yield 'hashes', commands(
            ('HGETALL', 'h'), ('HSET', 'h', 'z', 1), ('HSET', 'h', 'a', b'\xff'),
            ('HSET', 'h', 'z', 5), ('HINCRBY', 'h', 'z', -6), ('HGETALL', 'h'),
            ('HINCRBY', 'h', 'a', 1), ('HDEL', 'h', 'z'), ('HDEL', 'h', 'z'),
            ('HINCRBY', 'h', 'z', 2**63-1), ('HINCRBY', 'h', 'z', 1),
            ('HGET', 'h', 'z'), ('HGETALL', 'h'), ('HGET', 'h', 'absent'),
            ('HDEL', 'h', 'a'), ('HDEL', 'h', 'z'), ('GET', 'h'),
            ('HINCRBY', 'h', 'z', 'bad'), ('GET', 'h'), ('HGETALL', 'n'))
    if through >= 6:
        yield 'ties', ties()
        rows = []
        for first in range(0, 5000, 250):
            pairs = []
            for i in range(first, first+250):
                pairs.extend([i//5 - 500, f'm{i:04}'])
            rows.append(('ZADD', 'z', *pairs))
        yield 'scores', commands(
            *rows, ('ZRANK', 'z', 'm0100'), ('ZRANK', 'z', 'm4999'),
            ('ZADD', 'z', -501, 'm4999', 499, 'm0001'),
            ('ZRANGE', 'z', 0, -1), ('ZRANGE', 'z', -5, -1),
            ('ZRANK', 'z', 'm0001'), ('ZRANK', 'z', 'missing'),
            ('ZRANGEBYSCORE', 'z', -2, 4), ('ZRANGEBYSCORE', 'z', 4, -1),
            ('ZSCORE', 'z', 'm4999'), ('ZSCORE', 'z', 'missing'),
            ('ZADD', 'z', 7, 'm0000', 'bad', 'x'), ('ZSCORE', 'z', 'm0000'),
            ('ZADD', 'binary', 2, b'\xff', 2, b'a\x00', 2, b'a', 2, b''),
            ('ZRANGEBYSCORE', 'binary', 2, 2))
    if through >= 7:
        yield 'dispatch', errors()
    if through >= 8:
        yield 'sessions', transactions()
    if through >= 11:
        yield 'lookup', commands(
            ('HINCRBY', 'hot', 'items', 8), ('HGETALL', 'hot'), ('HGETALX', 'hot'),
            ('HINCRBY', 'hot', 'items', 1), ('HGETALL', 'hot'),
            ('ZADD', 'scores', 2, 'x', 2, 'y'), ('ZSCORE', 'scores', 'x'),
            ('ZADD', 'scores', -1, 'y'), ('ZRANK', 'scores', 'y'),
            ('ZADD', 'scores', 1, 'x'), ('ZRANGE', 'scores', 0, -1),
            ('ZADD', 'scores', 1, 'x'), ('DEL', 'scores'), ('GET', 'scores'),
            ('SET', 'hot', 0), ('GET', 'scores'), ('GET', 'hot'), ('GET', 'HOT'))
        yield 'inline', b''.join(packet(9, data) + packet(9) for data in (
            b'\r\n', b'only\n', b'two\rx', b'  word   \r\n', b'x ' * 1024 + b'\r\n',
            b'x ' * 1025 + b'\r\n'))


def errors():
    arities = {
        1: 'TRACE SWEEP',
        2: 'TIME TTL DEL GET INCR DECR LPOP RPOP HGETALL',
        3: 'EXPIRE SET APPEND INCRBY DECRBY LPUSH RPUSH HGET HDEL ZRANK ZSCORE',
        4: 'HSET HINCRBY LRANGE LTRIM ZADD ZRANGE ZRANGEBYSCORE',
    }
    rows = [('NONE',), ('get', 'n'), (b'',), (b'GET\0', 'n')]
    for count, names in arities.items():
        for name in names.split():
            if count > 1:
                rows.append((name, *(['x'] * (count - 2))))
            rows.append((name, *(['x'] * count)))
    rows.extend([
        ('SET', 'text', 4), ('LPUSH', 'text', 'a'), ('HSET', 'text', 'x', 3),
        ('ZADD', 'text', 1, 'x'), ('GET', 'text'), ('LPUSH', 'list', 2),
        ('APPEND', 'list', 'x'), ('INCR', 'list'), ('HDEL', 'list', 'q'),
        ('ZRANK', 'list', 'x'), ('LRANGE', 'list', 0, -1),
        ('HSET', 'hash', 'x', 9), ('GET', 'hash'), ('RPOP', 'hash'),
        ('ZRANGE', 'hash', 0, 1), ('HGETALL', 'hash'), ('ZADD', 'set', 1, 'k'),
        ('GET', 'set'), ('HGET', 'set', 'k'), ('LTRIM', 'set', 0, -1),
        ('ZSCORE', 'set', 'k'), ('INCRBY', 'text', 'bad'),
        ('DECRBY', 'text', -(2**63)), ('GET', 'text'),
    ])
    return commands(*rows)


def ties():
    return commands(('ZADD', 't', 1, 'b'), ('ZADD', 't', 1, 'a'), ('ZRANGE', 't', 0, -1))


def transactions():
    def send(client, *rows):
        return packet(client, b''.join(frame(*row) for row in rows))

    return b''.join([
        send(1, ('SET', 'w', 8), ('WATCH', 'w'), ('MULTI',), ('INCR', 'w')),
        send(2, ('INCR', 'w')),
        send(1, ('GET', 'w'), ('EXEC',), ('GET', 'w')),
        # Watching an absent key must see an intervening create and delete.
        send(3, ('WATCH', 'aba'), ('WATCH', 'w')),
        send(2, ('SET', 'aba', 1), ('DEL', 'aba')),
        send(3, ('WATCH', 'aba'), ('MULTI',), ('SET', 'w', 0), ('EXEC',)),
        send(1, ('WATCH', 'w'), ('MULTI',), ('INCR', 'w'), ('GET', 'w')),
        send(2, ('GET', 'w'), ('INCRBY', 'w', 'bad'), ('INCR', 'else')),
        send(1, ('SET', 'copy', b'\0binary\r\n'), ('LPUSH', 'copy', 5), ('GET', 'copy')),
        send(1, ('EXEC',), ('GET', 'w')),
        send(1, ('MULTI',), ('SET', 'w', -2), ('DISCARD',), ('GET', 'w')),
        send(1, ('MULTI',), ('SET', 'w', 0), ('BAD',), ('GET',), ('EXEC',), ('GET', 'w')),
        send(1, ('WATCH', 'w'), ('UNWATCH',), ('MULTI',)),
        send(2, ('SET', 'w', 22)),
        send(1, ('GET', 'w'), ('EXEC',), ('MULTI',), ('EXEC',)),
        send(1, ('TIME', 30), ('EXPIRE', 'w', 2), ('WATCH', 'w'), ('MULTI',)),
        send(2, ('TIME', 32)),
        send(1, ('SET', 'w', 42), ('EXEC',), ('GET', 'w'), ('TRACE',)),
        send(4, ('EXEC',), ('DISCARD',), ('WATCH',), ('MULTI',), ('WATCH', 'w'),
             ('MULTI',), ('EXEC',), ('MULTI',), ('SET', 'w', 3)),
        packet(4),
        send(4, ('EXEC',), ('GET', 'w')),
        *(packet(i) for i in range(1, 5)),
    ])


def record(*rows):
    body = b''.join(frame(*row) for row in rows)
    return struct.pack('>Q', len(body)) + body


def recovery_rows():
    base = [
        ('TIME', 12), ('SET', 's', b'a\x00'), ('SET', 'n', -3),
        ('RPUSH', 'l', 1), ('LPUSH', 'l', 2), ('HSET', 'h', 'z', 7),
        ('HSET', 'h', 'a', 'v'), ('ZADD', 'z', 5, 'b', 5, 'a'),
        ('EXPIRE', 's', 5), ('SET', 'gone', 'x'), ('EXPIRE', 'gone', 2),
        ('TIME', 14), ('WATCH', 'gone'), ('TIME', 13), ('UNWATCH',),
        ('MULTI',), ('SET', 'n', 50), ('DISCARD',),
    ]
    # Discarded writes never appear. The watch expired 'gone' at tick 14.
    prefix = b''.join(record(row) for row in base[:12] + [('TTL', 'gone'), ('TIME', 13)])
    changes = [('INCR', 'n'), ('APPEND', 's', b'\xff')]
    batch = [('MULTI',), *changes, ('EXEC',)]
    reads = [
        ('GET', 's'), ('GET', 'n'), ('LRANGE', 'l', 0, -1), ('HGETALL', 'h'),
        ('ZRANGE', 'z', 0, -1), ('TTL', 's'), ('GET', 'gone'), ('TRACE',),
        ('INCR', 'n'),
    ]
    return base, batch, reads, prefix, record(*changes)


def rewrite_streams():
    # An unswept key is already due at capture. A backwards clock jump
    # after restart makes it readable again. A swept key stays gone.
    setup = commands(
        ('TIME', 1), ('SET', 'slot', 'obsolete'), ('DEL', 'slot'),
        *(('SET', 'over', f'obsolete-{i}') for i in range(48)),
        ('SET', 'over', 'live'), ('SET', 'gone', 'v'), ('EXPIRE', 'gone', 2),
        ('SET', 'lazy', 'v'), ('EXPIRE', 'lazy', 2),
        ('SET', 'due', 'available'), ('EXPIRE', 'due', 5),
        ('SET', 'counter', 8), ('EXPIRE', 'counter', 15),
        ('RPUSH', 'list', 'tail'), ('LPUSH', 'list', b'\0\xff'),
        ('HSET', 'hash', 'z', 1), ('HSET', 'hash', 'a', 2),
        ('ZADD', 'sorted', 3, 'b', 3, 'a', 4, 'c'),
        ('TIME', 3), ('GET', 'lazy'), ('SWEEP',), ('TIME', 7))
    setup += packet(1, b'WATCH counter\r\nMULTI\r\nINCR counter\r\n')
    # These packets are interleaved with writes of individual frozen records.
    during = b''.join([
        packet(2, b'INCR counter\r\n'), packet(1, b'EXEC\r\n'),
        packet(2, b'MULTI\r\nHINCRBY hash z 7\r\nRPUSH list after\r\n'),
        packet(3, b'ZADD sorted 0 c\r\n'), packet(2, b'EXEC\r\n'),
        packet(4, b'SET slot first\r\nEXPIRE slot 9\r\n'),
        packet(3, b'SET new during\r\n'),
        packet(5, b'SET partial split'),
    ])
    after_publish = packet(5, b'-value\r\n') + commands(('APPEND', 'new', '-after'))
    reads = commands(
        ('TTL', 'counter'), ('GET', 'counter'), ('GET', 'over'), ('GET', 'gone'),
        ('TIME', 2), ('GET', 'due'), ('TTL', 'due'), ('GET', 'new'),
        ('GET', 'partial'), ('LRANGE', 'list', 0, -1), ('HGETALL', 'hash'),
        ('ZRANGE', 'sorted', 0, -1), ('ZRANK', 'sorted', 'c'), ('TRACE',),
        ('TIME', 16), ('SWEEP',), ('TRACE',), ('GET', 'slot'), ('GET', 'counter'))
    return setup, during, after_publish, reads
