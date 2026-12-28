import itertools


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


class Doc:
    def __init__(self):
        self.ignored = 0
        self.pending, self.released = [], []
        self.rows = []
        self.clock = [0] * 8

    def send(self, n, op):
        if self.clock[op[0]] >= op[1] or any(n == i for i, _ in self.pending):
            self.ignored += 1
            return
        self.pending.append((n, op))
        while True:
            for i, (index, message) in enumerate(self.pending):
                if all(a >= b for a, b in zip(self.clock, message[4])):
                    self.pending.pop(i)
                    self.released.append(index)
                    self.apply(message)
                    break
            else:
                return

    def visible(self):
        return sorted((k, c) for k, c, dead in self.rows if not dead)

    def apply(self, op):
        site, tick, key, char, needs = op
        self.clock[site] = tick
        if char:
            self.rows.append([key, char, None])
        else:
            for item in self.rows:
                if item[0] == key:
                    item[2] = site, tick

    def edit(self, site, at, char):
        view = self.visible()
        if at > len(view) or (not char and at == len(view)):
            return None
        tick = self.clock[site] + 1
        if char:
            before = view[at - 1][0] if at else ()
            after = view[at][0] if at < len(view) else ()
            key = between(before, after, site, tick)
        else:
            key = view[at][0]
        op = site, tick, key, char, self.clock.copy()
        self.apply(op)
        return op

    def render(self):
        text = ''.join(c for _, c in self.visible())
        digest = 0
        for c in text:
            digest = (digest * 257 + ord(c)) % 1000000007
        return f'[{text}] {digest}'


def predict(log):
    docs, ops = [Doc() for _ in range(8)], []
    cut, delayed = None, []
    ids = [()]
    for line in log.splitlines():
        cmd, *args = line.split()
        if cmd == 'reset':
            docs, ops = [Doc() for _ in range(8)], []
            cut, delayed = None, []
        elif cmd == 'send':
            site, n = map(int, args)
            if (site == cut) != (ops[n][0] == cut):
                delayed.append((site, n))
            else:
                docs[site].send(n, ops[n])
        elif cmd == 'cut':
            cut = int(args[0])
        elif cmd == 'heal':
            for site, n in delayed:
                docs[site].send(n, ops[n])
            cut, delayed = None, []
        elif cmd == 'ignored':
            yield f'ignored {docs[int(args[0])].ignored}'
        elif cmd == 'queue':
            d = docs[int(args[0])]
            yield ' '.join(map(str, ['released', *d.released, 'waiting', *(i for i, _ in d.pending)]))
        elif cmd == 'orders':
            for order in itertools.permutations(ops):
                replica = Doc()
                for op in order:
                    replica.apply(op)
                yield replica.render()
        elif cmd == 'both':
            view = docs[int(args[0])].render()
            yield f'agree {view} {view}'
        elif cmd == 'show':
            yield f'{args[0]} {docs[int(args[0])].render()}'
        elif cmd in ('ins', 'del'):
            site, at = map(int, args[:2])
            char = args[2] if cmd == 'ins' else ''
            op = docs[site].edit(site, at, char)
            if op is None:
                yield 'error position'
                continue
            _, tick, key, _, _ = op
            kind = '+' + char if char else '-'
            yield f'op {len(ops)} {site}:{tick} {kind} ' + '.'.join(map(str, key))
            ops.append(op)
        elif cmd == 'id':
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
