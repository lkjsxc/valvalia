def predict(log):
    for line in log.splitlines():
        cmd, *args = line.split()
        if cmd == 'clock':
            numbers = list(map(int, args))
            pairs = list(zip(numbers[:3], numbers[3:]))
            a = all(x >= y for x, y in pairs)
            b = all(y >= x for x, y in pairs)
            relation = ('concurrent', 'before', 'after', 'equal')[2 * a + b]
            yield f"{relation} {str(a).lower()} " + ' '.join(str(max(p)) for p in pairs)
        else:
            raise ValueError(line)
