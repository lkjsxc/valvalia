"""Independent page builder for the bounded fixture volume."""
import copy
import struct


def digest(data):
    result = 2166136261
    for byte in data:
        result = ((result ^ byte) * 16777619) & 0xffffffff
    return f'{result:08x}'


def seal(data):
    data = data[:62].ljust(62, b'\0')
    value = 1
    for byte in data:
        value = (value * 257 + byte) % 65521
    return data + struct.pack('<H', value)


class Volume:
    def __init__(self):
        self.epoch = 0
        self.ids = {'': 0}
        self.dirs = {'': [None] * 4}
        self.files = {}
        self.versions = {0: 1}
        self.maps = {}
        self.physical = [bytearray(64) for _ in range(32)]

    def create(self, path, directory):
        parent = path.rpartition('/')[0]
        table = self.dirs[parent]
        table[table.index(None)] = path
        i = min(set(range(8)) - set(self.ids.values()))
        self.ids[path] = i
        self.versions[i] = 1
        if directory:
            self.dirs[path] = [None] * 4
        else:
            self.files[path] = bytearray()
            self.maps[i] = {}

    def unlink(self, path):
        table = self.dirs[path.rpartition('/')[0]]
        table[table.index(path)] = None
        del self.files[path]
        del self.maps[self.ids.pop(path)]

    def rename(self, path, new):
        old = self.dirs[path.rpartition('/')[0]]
        dest = self.dirs[new.rpartition('/')[0]]
        if dest is old:
            old[old.index(path)] = new
        else:
            old[old.index(path)] = None
            dest[dest.index(None)] = new
        self.ids[new] = self.ids.pop(path)
        self.files[new] = self.files.pop(path)

    def used(self):
        return {d for runs in self.maps.values() for d in runs.values()}

    def io(self, path, offset, data, cache):
        i = self.ids[path]
        buf = self.files[path]
        write = isinstance(data, bytes)
        if write:
            self.versions[i] += 1
            buf.extend(bytes(max(0, offset + len(data) - len(buf))))
            buf[offset:offset+len(data)] = data
        else:
            data = buf[offset:offset+data]
        for j in range(offset//64, (offset+len(data)+63)//64):
            if j not in self.maps[i]:
                if not write:
                    continue
                self.maps[i][j] = min(set(range(32)) - self.used())
            p = self.maps[i][j]
            self.physical[p][:] = buf[64*j:64*j+64].ljust(64, b'\0')
            cache.access(p+17, write, self.physical[p])
        if not write:
            cache.trace.append(f'read {path} {data.hex()}')

    def image(self):
        pages = [bytes(64) for _ in range(49)]
        used = self.used()
        pages[0] = seal(struct.pack('<2sHIBIB', b'BT', self.epoch,
                                    sum(1 << i for i in self.ids.values()), 8-len(self.ids),
                                    sum(1 << i for i in used), 32-len(used)))
        for path, i in self.ids.items():
            parent = self.ids[path.rpartition('/')[0]]
            is_dir = path in self.dirs
            runs = []
            for j, d in sorted(self.maps.get(i, {}).items()):
                if runs and (runs[-1][0]+runs[-1][2], runs[-1][1]+runs[-1][2]) == (j, d):
                    runs[-1][2] += 1
                else:
                    runs.append([j, d, 1])
            head = struct.pack('<4BHH', 1+is_dir, i, parent, len(runs),
                               len(self.files.get(path, b'')), self.versions[i])
            pages[i+1] = seal(head + b''.join(map(bytes, runs)))
            if is_dir:
                for k, child in enumerate(self.dirs[path]):
                    if child:
                        name = child.rpartition('/')[2].encode()
                        slot = struct.pack('<BB14s', len(name), self.ids[child], name)
                        b = pages[i+9]
                        pages[i+9] = b[:k*16]+slot+b[k*16+16:]
        pages[17:] = list(map(bytes, self.physical))
        return pages

    def tree(self):
        rows = [s+'/' for s in self.dirs if s]
        rows += [f'{s} {len(v)} {digest(v)}' for s, v in self.files.items()]
        return ['tree'] + sorted(rows)


class Clock:
    def __init__(self, trace):
        self.trace = trace
        self.slots = [None] * 3
        self.recent = set()
        self.dirty = set()
        self.data = [bytes(64)] * 3
        self.hand = 0

    def flush(self, slot):
        old = self.slots[slot]
        if old in self.dirty:
            self.trace.append(f'back {old} {slot}')
            self.dirty.remove(old)

    def access(self, page, write, data):
        if page in self.slots:
            s = self.slots.index(page)
            self.trace.append(f'hit {page} {s}')
        else:
            self.trace.append(f'miss {page}')
            while self.slots[self.hand] in self.recent:
                self.recent.remove(self.slots[self.hand])
                self.hand = (self.hand+1) % 3
            s = self.hand
            old = self.slots[s]
            if old is not None:
                self.flush(s)
                self.trace.append(f'evict {old} {s}')
            self.slots[s] = page
            self.hand = (s+1) % 3
            self.trace.append(f'fill {page} {s}')
        self.data[s] = bytes(data)
        self.recent.add(page)
        if write:
            self.dirty.add(page)


def replay(log, images):
    trace = []
    logical = []
    cache = Clock(trace)
    v = Volume()
    (images / 'start.img').write_bytes(b''.join(v.image()))
    stable = copy.deepcopy(v)
    for line in log:
        op, *a = line.split()
        if op in ('mkdir', 'create'):
            v.create(a[0], op == 'mkdir')
        elif op == 'write':
            v.io(a[0], int(a[1]), a[2].encode(), cache)
        elif op == 'read':
            v.io(a[0], int(a[1]), int(a[2]), cache)
            logical.append(trace[-1])
        elif op == 'rename':
            v.rename(*a)
        elif op == 'unlink':
            v.unlink(a[0])
        elif op == 'crash':
            v = copy.deepcopy(stable)
            cache = Clock(trace)
            trace.append(f'crash {v.epoch}')
            logical.extend([trace[-1]] + v.tree())
            trace.extend(v.tree())
        elif op == 'sync':
            for s in range(3):
                cache.flush(s)
            v.epoch += 1
            changes = [i for i, pair in enumerate(zip(stable.image(), v.image()))
                       if pair[0] != pair[1]]
            n = len(changes)
            writes = [f'intent {j} {changes[j//2]}' for j in range(2*n)]
            writes += [f'install {i}' for i in changes]
            writes += [f'erase {i}' for i in range(2*n)]
            for step, movement in enumerate(writes, 1):
                epoch = stable.epoch if step < 2*n else v.epoch
                trace.extend([movement, f'cut {step} {epoch}'])
            stable = copy.deepcopy(v)
            trace.append(f'sync {v.epoch}')
            logical.extend([trace[-1]] + v.tree())
            trace.extend(v.tree())
        else:
            raise ValueError(op)
    for s in range(3):
        cache.flush(s)
    trace += v.tree()
    logical += v.tree()
    encode = lambda rows: ('\n'.join(rows)+'\n').encode()
    return encode(trace), encode(logical), b''.join(stable.image()) + bytes(98*64), b''.join(cache.data)


def intent(target, changed):
    body = bytes([0x42, 1, 0, target]) + changed[62:] + changed[:62] + bytes(58)
    checksum = 1
    for b in body:
        checksum = (checksum * 257 + b) % 65521
    return body + struct.pack('<H', checksum + 1)


def damaged(images):
    v = Volume()
    for path in ('/a', '/b'):
        v.create(path, False)
        v.io(path, 0, path.encode(), Clock([]))
    clean = v.image() + [bytes(64)] * 98
    for name in ('clean', 'leak', 'double', 'data-count', 'node-count',
                 'unmarked', 'orphan', 'torn'):
        pages = clean.copy()
        header = bytearray(clean[0])
        if name == 'leak':
            header[9] |= 4
            header[13] -= 1
        elif name == 'data-count':
            header[13] += 1
        elif name == 'node-count':
            header[8] -= 1
        elif name == 'unmarked':
            header[9] &= ~1
            header[13] += 1
        elif name == 'orphan':
            pages[9] = bytes(16) + clean[9][16:]
        elif name in ('double', 'torn'):
            replacement = bytearray(clean[3])
            replacement[9] = 0
            changed = seal(bytes(replacement))
            if name == 'double':
                pages[3] = changed
            else:
                # An interrupted first record. Both inode seals are valid,
                # but the second half of the WAL record was never written.
                record = intent(3, changed)
                assert len(record) == 128 and any(record[64:])
                pages[49] = record[:64]
        pages[0] = seal(bytes(header))
        (images / f'{name}.img').write_bytes(b''.join(pages))
