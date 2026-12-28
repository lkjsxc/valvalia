def between(left, right, site, tick):
    prefix = []
    while True:
        a = left[0] if left else 0
        b = right[0] if right else 2**30
        if b - a > 1:
            return tuple(prefix + [(a + b) // 2, site + 1, tick])
        prefix.append(a)
        left = left[1:]
        right = right[1:] if a == b else ()


def predict(log):
    ids = [()]
    for line in log.splitlines():
        cmd, *args = line.split()
        if cmd == 'id':
            site, tick, a, b = map(int, args)
            key = between(ids[a], ids[b], site, tick)
            ids.append(key)
            yield '.'.join(map(str, key)) + ' ' + str(sorted(ids[1:]).index(key))
        elif cmd == 'clock':
            numbers = list(map(int, args))
            pairs = list(zip(numbers[:3], numbers[3:]))
            a = all(x >= y for x, y in pairs)
            b = all(y >= x for x, y in pairs)
            relation = ('concurrent', 'before', 'after', 'equal')[2 * a + b]
            yield f"{relation} {str(a).lower()} " + ' '.join(str(max(p)) for p in pairs)
        else:
            raise ValueError(line)
