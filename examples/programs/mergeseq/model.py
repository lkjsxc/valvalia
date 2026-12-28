import itertools
from copy import deepcopy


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
        self.marker = ()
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
                    item[2] = min(item[2] or (site, tick), (site, tick))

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

    def queue(self):
        return ' '.join(map(str, ['released', *self.released, 'waiting', *(i for i, _ in self.pending)]))

    def render(self):
        text = ''.join(c for _, c in self.visible())
        digest = 0
        for c in text:
            digest = (digest * 257 + ord(c)) % 1000000007
        return f'[{text}] {digest}'


def speed(rounds, seed):
    docs = [Doc() for _ in range(4)]
    sent = digest = 0

    def draw():
        nonlocal seed
        seed = seed * 48271 % 2147483647
        return seed

    for _ in range(rounds):
        for inserting in (True, False):
            batch = [d.edit(i, 0, chr(97 + draw() % 26)) if inserting else d.edit(i, i, '')
                     for i, d in enumerate(docs)]
            for i, d in enumerate(docs):
                order = list(range(4))
                for end in (3, 2, 1):
                    j = draw() % (end + 1)
                    order[end], order[j] = order[j], order[end]
                for peer in order:
                    if i != peer:
                        d.apply(batch[peer])
                        sent += 1
            if inserting:
                text, = {d.render() for d in docs}
                for b in text.encode():
                    digest = (digest * 131 + b) % 1000000007
            else:
                for d in docs:
                    assert not d.visible()
                    d.rows.clear()
    yield f'edits {rounds * 8} sends {sent} digest {digest} seed {seed}'
    for i, doc in enumerate(docs):
        yield f'{i} tick {doc.clock[i]} {doc.render()}'


def predict(log):
    docs, ops = [Doc() for _ in range(8)], []
    cut, delayed = None, []
    saved = []
    ids = [()]
    for line in log.splitlines():
        cmd, *args = line.split()
        if cmd == 'reset':
            docs, ops = [Doc() for _ in range(8)], []
            cut, delayed = None, []
            saved = []
        elif cmd == 'save':
            i = int(args[0])
            yield f'saved {len(saved)} {i} {len(ops)}'
            saved.append((i, len(ops), deepcopy(docs[i])))
        elif cmd == 'inspect':
            slot = int(args[0])
            s, at, d = saved[slot]
            yield f'snapshot {slot} from {s} at {at} {d.render()} {d.queue()}'
        elif cmd in ('load', 'join'):
            i, slot = map(int, args)
            image = saved[slot][2]
            if cmd == 'join' and (any(docs[i].clock) or docs[i].pending):
                yield 'error occupied'
            elif docs[i].clock[i] != image.clock[i]:
                yield 'error reuse'
            else:
                docs[i] = deepcopy(image)
                docs[i].marker = ()
                yield f'loaded {i} {slot}'
        elif cmd in ('compact', 'size', 'sweep'):
            d = docs[int(args[0])]
            dead = [row for row in d.rows if row[2]]
            remove = [r for r in dead if all(x.clock[r[2][0]] >= r[2][1] for x in docs)]
            blocked = len(dead) - len(remove)
            if cmd == 'size':
                digits = sum(len(r[0]) for r in d.rows)
                yield f'slots {len(d.rows)} dead {len(dead)} blocked {blocked} digits {digits}'
            elif cmd == 'compact' and blocked:
                yield f'error unstable {blocked}'
            else:
                for row in remove:
                    d.rows.remove(row)
                yield f'removed {len(remove)} retained {blocked}'
        elif cmd in ('delta', 'pull'):
            i, j = map(int, args)
            d = docs[i]
            pending = {n for n, _ in d.pending}
            buffered = transit = 0
            numbers = []
            for n, (writer, tick, *_) in enumerate(ops):
                if d.clock[writer] < tick <= docs[j].clock[writer]:
                    if n in pending:
                        buffered += 1
                    elif (i, n) in delayed:
                        transit += 1
                    else:
                        numbers.append(n)
            yield ' '.join(map(str, ['delta', *numbers, 'buffered', buffered, 'transit', transit]))
            if cmd == 'pull':
                for n in numbers:
                    if (i == cut) != (j == cut):
                        delayed.append((i, n))
                    else:
                        d.send(n, ops[n])
        elif cmd == 'why':
            i, n = map(int, args)
            d = docs[i]
            site, tick, _, _, needs = ops[n]
            prefix = f'{site}:{tick}'
            missing = sorted((a, b, k) for k, (a, b, *_) in enumerate(ops)
                             if d.clock[a] < b <= needs[a])
            if d.clock[site] >= tick:
                yield prefix + ' seen'
            elif not missing:
                yield prefix + ' ready'
            else:
                queued = {k for k, _ in d.pending}
                deps = [f'{a}:{b}' + ('*' if k in queued else '') for a, b, k in missing]
                yield prefix + ' needs ' + ' '.join(deps)
        elif cmd == 'sync':
            site = int(args[0])
            for n, op in enumerate(ops):
                if (site == cut) != (op[0] == cut):
                    delayed.append((site, n))
                else:
                    docs[site].send(n, op)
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
            yield d.queue()
        elif cmd == 'speed':
            yield from speed(*map(int, args))
        elif cmd == 'search':
            digest = count = 0
            views = set()
            for order in itertools.permutations(range(len(ops))):
                count += 1
                for site in range(8):
                    d = Doc()
                    for j in range(len(ops)):
                        index = order[(j + site) % len(ops)]
                        d.send(index, ops[index])
                    assert not d.pending
                    views.add(d.render())
                    for b in d.render().encode():
                        digest = (digest * 131 + b) % 1000000007
            view, = views
            yield f'orders {count} replicas 8 digest {digest} {view}'
        elif cmd == 'orders':
            for order in itertools.permutations(ops):
                replica = Doc()
                for op in order:
                    replica.apply(op)
                yield replica.render()
        elif cmd == 'both':
            view = docs[int(args[0])].render()
            yield f'agree {view} {view}'
        elif cmd == 'all':
            for i, d in enumerate(docs):
                yield f'{i} {d.render()}'
        elif cmd in ('seek', 'read', 'locate'):
            d = docs[int(args[0])]
            view = d.visible()
            prefix = [k for k, _ in view if k <= d.marker]
            if cmd == 'seek':
                at = int(args[1])
                if at > len(view):
                    yield 'error position'
                else:
                    d.marker = view[at - 1][0] if at else ()
            elif cmd == 'read':
                page = view[len(prefix):len(prefix) + int(args[1])]
                if page:
                    d.marker = page[-1][0]
                text = ''.join(c for _, c in page)
                state = 'more' if len(page) + len(prefix) < len(view) else 'end'
                yield f'page [{text}] {state}'
            elif d.marker:
                state = 'live' if d.marker in prefix else 'deleted'
                yield f'gap {len(prefix)} {state} ' + '.'.join(map(str, d.marker))
            else:
                yield 'gap 0 start'
        elif cmd == 'audit':
            d = docs[int(args[0])]
            yield f'audit {args[0]} ok {len(d.visible())}'
        elif cmd == 'show':
            yield f'{args[0]} {docs[int(args[0])].render()}'
        elif cmd in ('ins', 'del'):
            site, at = map(int, args[:2])
            char = args[2] if cmd == 'ins' else ''
            if char == 'space':
                char = ' '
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
