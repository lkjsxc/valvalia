"""Interval oracle. No decoder state is carried from tick to tick."""
from dataclasses import dataclass

def boolean(value):
    return str(bool(value)).lower()


@dataclass
class Case:
    tx: list
    rx: list
    preset: str = "E4"
    delay: int = 3

    def line(self, cmd):
        def wire(runs):
            return " ".join(f"{length} {v}" for length, v in runs)
        return f"{cmd} 300 700 {self.delay} {self.preset} | {wire(self.tx)} | {wire(self.rx)}\n"


class Sweep:
    def __init__(self, runs):
        self.end = 0
        self.high = []
        self.falls = []
        self.spans = []
        bit, source = True, 0
        for i, (n, level) in enumerate(runs, 1):
            start = self.end
            self.end += n
            if level <= 300 or level >= 700:
                if bit and level <= 300:
                    self.falls.append(start)
                bit, source = level >= 700, i
            self.spans.append((start, self.end, level, i, bit, source))
            if bit:
                self.high.append((start, self.end))

    def levels(self, side):
        rows = []
        for start, _, _, i, bit, force in self.spans:
            rows.append(f"level {side} {i} {start} {boolean(bit)} {force}\n")
            if start in self.falls:
                rows.append(f"fall {side} {start}\n")
        return "".join(rows)


def levels():
    a = [(3, 500), (2, 300), (1, 100), (1, 699), (2, 700), (2, 900), (1, 301), (1, 0)]
    b = [(3, 0), (1, 1023), (2, 0)]
    for c in [Case(a, b), Case([], a), Case([(1, 100)] * 128, [])]:
        yield c.line("levels"), "@1\n" + Sweep(c.tx).levels(1) + Sweep(c.rx).levels(2)

def frame(byte, preset="E4", bad=False, low=False):
    parity = (byte.bit_count() + (preset[0] == "O") + bad) % 2
    bits = [0] + [(byte >> i) & 1 for i in range(8)] + [parity, not low]
    return [(int(preset[1]), 900 if b else 100) for b in bits]


def levels_at_ticks(runs):
    return [(1, level) for length, level in runs for _ in range(length)]


def count_high(sweep, a, b):
    return sum(max(0, min(b, end) - max(a, start)) for start, end in sweep.high)


def trials(sweep, preset):
    width = int(preset[1])
    busy = -1
    for start in sweep.falls:
        if start <= busy:
            continue
        votes = []
        for k in range(11):
            m = start + width*k + width//2
            if m+1 >= sweep.end:
                busy = sweep.end
                break
            high = count_high(sweep, m-1, m+2) >= 2
            mask = sum(count_high(sweep, m+j-1, m+j) << j for j in range(3))
            votes.append((k, m, mask, high))
            busy = m+1
            if k == 0 and high:
                break
        yield start, votes


def vote_rows(side, sweep, preset):
    for trial, (_, votes) in enumerate(trials(sweep, preset), 1):
        for k, m, mask, high in votes:
            yield f"vote {side} {trial} {k} {m-1} {m} {m+1} {mask} {boolean(high)}\n"


def vote_cases():
    for preset in ("E4", "O4", "E8", "O8"):
        width = int(preset[1])
        a = levels_at_ticks(frame(0, preset))
        b = a.copy()
        m = width + width//2
        a[m] = (1, 900)
        b[m-1] = b[m+1] = (1, 900)
        yield Case(a, b, preset)
        yield Case(frame(53, preset), a[:m+1], preset)


def sampling():
    for c in vote_cases():
        yield c.line("votes"), "@1\n" + "".join(
            row for side, runs in enumerate((c.tx, c.rx), 1)
            for row in vote_rows(side, Sweep(runs), c.preset))

def value(votes):
    return sum(high << (k-1) for k, _, _, high in votes[1:9])


def data_rows(side, sweep, preset):
    for trial, (s, votes) in enumerate(trials(sweep, preset), 1):
        if votes and votes[0][3]:
            yield f"false {side} {trial} {s} {votes[0][1]+1}\n"
        elif len(votes) >= 9:
            yield f"data {side} {trial} {s} {votes[8][1]+1} {value(votes)}\n"


def start_cases():
    yield Case([(1, 100), (3, 900)] + frame(129), [(100, 100)])
    # Falling on tick three must be ignored even though this vote rejects.
    yield Case([(1, 100), (2, 900), (50, 100)], frame(85)+frame(170))
    yield Case(frame(255, "O8"), frame(0, "O8"), "O8")
    yield Case(frame(1) + [(1, 100)], [(35, 100)])


def starts():
    for c in start_cases():
        yield c.line("data"), "@1\n" + "".join(
            row for side, runs in enumerate((c.tx, c.rx), 1)
            for row in data_rows(side, Sweep(runs), c.preset))

@dataclass
class Frame:
    trial: int
    start: int
    tick: int
    byte: int
    parity: bool
    stop: bool

    def fields(self):
        return f"{self.byte} {boolean(self.parity)} {boolean(self.stop)}"


def decisions(sweep, preset):
    for n, (s, votes) in enumerate(trials(sweep, preset), 1):
        if votes and votes[0][3]:
            yield f"false {{side}} {n} {s} {votes[0][1]+1}\n"
        elif len(votes) == 11:
            odd = sum(v[-1] for v in votes[1:10]) % 2
            yield Frame(n, s, votes[10][1]+1, value(votes),
                        odd != (preset[0] == "O"), not votes[10][3])
        else:
            k = len(votes)
            w = int(preset[1])
            a = s + k*w + w//2 - 1
            count = max(0, sweep.end - a)
            mask = sum(count_high(sweep, a+j, a+j+1) << j for j in range(count))
            known = min(8, max(0, k-1))
            yield f"short {{side}} {n} {s} {sweep.end} {k} {known} {value(votes)} {count} {mask}\n"


def frame_rows(side, sweep, preset):
    for d in decisions(sweep, preset):
        if isinstance(d, Frame):
            yield f"frame {side} {d.trial} {d.start} {d.tick} {d.fields()}\n"
        else:
            yield d.format(side=side)


def frame_text(c):
    return "".join(row for side, runs in enumerate((c.tx, c.rx), 1)
                   for row in frame_rows(side, Sweep(runs), c.preset))


def short_cases():
    data = levels_at_ticks(frame(167))
    for n in (1, 2, 3, 4, 7, 13, 19, 35, 38, 41, 42, 43):
        yield Case(data[:n], [])
    yield Case(frame(21, "O8", True, True), frame(21, "O8"), "O8")


def matrix():
    for byte in range(256):
        for bad in (False, True):
            for low in (False, True):
                yield Case(frame(byte, bad=bad, low=low), [(3,900)] + frame(byte))


def frames():
    for group in (vote_cases(), start_cases(), short_cases(), matrix()):
        for c in group:
            yield c.line("frames"), "@1\n" + frame_text(c)


def full(runs, preset):
    return [t for t in decisions(Sweep(runs), preset) if isinstance(t, Frame)]


def echo_rows(c):
    from itertools import zip_longest
    for n, (a,b) in enumerate(zip_longest(full(c.tx,c.preset), full(c.rx,c.preset)), 1):
        if a is None:
            yield f"extra {n} {b.fields()}\n"
        elif b is None:
            yield f"missing {n} {a.fields()}\n"
        else:
            d = b.start - a.start
            flags = " ".join(map(boolean, (a.byte != b.byte, d < 0, d > c.delay)))
            yield f"echo {n} {a.fields()} {b.fields()} {d} {flags}\n"


def echo_cases():
    for gap in (2, 3, 4):
        yield Case(frame(4), [(gap, 900)] + frame(4))
    yield Case([(2, 900)] + frame(255, bad=True, low=True), frame(13, low=True))
    yield Case(frame(4) + frame(7), frame(4, bad=True))
    yield Case([], frame(5) + frame(1, low=True))
    yield Case([(1, 0), (3, 1023)] + frame(9) + [(2, 0)], frame(9))
    yield Case(frame(6, low=True) + [(1,900)] + frame(8),
               frame(6) + frame(3, bad=True), delay=0)
    yield Case(frame(2), frame(2), delay=0)


def echoes():
    for c in echo_cases():
        yield c.line("echo"), "@1\n" + "".join(echo_rows(c))


def sample_row(sweep,t):
    a, b, v, i, bit, source = next(x for x in sweep.spans if x[0] <= t < x[1])
    text = f"sample {t} {i} {a} {b} {v} {boolean(bit)}"
    if source:
        f, g, value = sweep.spans[source-1][:3]
        yield f"{text} force {source} {f} {g} {value}\n"
    else:
        yield f"{text} initial\n"


def proof(c, side, n, k):
    sweep = Sweep([c.tx, c.rx][side-1])
    prefix = f"vote {side} {n} {k} "
    row = next((r for r in vote_rows(side, sweep, c.preset) if r.startswith(prefix)), None)
    if row:
        yield row
        times = list(map(int, row.split()[4:7]))
        for t in times:
            yield from sample_row(sweep,t)
        high = count_high(sweep, times[0], times[2]+1)
        yield f"majority {3-high} low {high} high\n"
    else:
        yield "no vote\n"
    for j,runs in enumerate([c.tx, c.rx], 1):
        frames = full(runs, c.preset)
        if frames:
            f = frames[0]
            yield f"first {j} {f.trial} parity {boolean(f.parity)} {boolean(not f.parity)}\n"
        else:
            yield f"first {j} none\n"
    yield "same data and boundaries\n"


def proofs():
    a = [(5,100), (1,500), (1,900), (33,100), (4,900)]
    c = Case(a, [(1,100), (3,900)] + frame(64,bad=True))
    for side, n, k in [(1,1,1), (2,2,9), (2,1,0), (1,8,2)]:
        yield c.line(f"proof/{side}/{n}/{k}"), "@1\n" + "".join(proof(c,side,n,k))
    c = Case(frame(35,"O8") + frame(3,"O8"), [], "O8")
    yield c.line("proof/1/2/10"), "@1\n" + "".join(proof(c,1,2,10))


def visited(sweep, preset, jump):
    if not jump:
        return sweep.end
    times = {r[0] for r in sweep.spans}
    w = int(preset[1])
    for s, votes in trials(sweep,preset):
        for k,m,mask,high in votes:
            times.update(range(m-1,m+2))
        if len(votes) < 11 and not (votes and votes[0][3]):
            times.update(range(s + len(votes)*w + w//2 - 1, sweep.end))
    return len(times)


def trace_rows(c):
    for side,runs in enumerate([c.tx,c.rx],1):
        sweep = Sweep(runs)
        yield from vote_rows(side,sweep,c.preset)
        yield from frame_rows(side,sweep,c.preset)
        bit,source = sweep.spans[-1][4:] if runs else (True,0)
        total = len(list(trials(sweep,c.preset)))
        yield f"end {side} {sweep.end} {boolean(bit)} {source} {total} false true\n"
    yield from echo_rows(c)


def long_cases():
    yield Case([(32000,900)]+frame(63), [(32768,100)])
    yield Case(frame(85)+frame(170), frame(0)+frame(0,low=True))
    yield Case([(1,100),(87,500),(6,700),(11,0)], [], "E8")
    yield Case([(1,100),(2,900),(1,100),(100,500)], [(1,100),(2,500)])
    yield Case([(1,100)] * 44 + [(1,900),(3,100)], frame(7))


def traces():
    for c in long_cases():
        rows = "".join(trace_rows(c))
        for cmd in ("ticks", "jump"):
            a,b = [visited(Sweep(r), c.preset, cmd == "jump") for r in (c.tx,c.rx)]
            yield c.line(cmd), f"@1\n{rows}visited {a} {b}\n"


def prefix(runs, end):
    return [(min(end,b)-a,v) for a,b,v,*_ in Sweep(runs).spans if a<end]


def snapshot(runs, preset, side, end, done):
    data = Sweep(prefix(runs, end))
    bit,source = data.spans[-1][4:] if data.spans else (True,0)
    outcomes = list(decisions(data,preset))
    count = len(outcomes)
    decided = count
    state = "idle"
    if not done and outcomes and str(outcomes[-1]).startswith("short "):
        decided -= 1
        row = outcomes[-1].split()
        state = "live " + " ".join([row[3], *row[5:]])
    frames = sum(isinstance(d, Frame) for d in outcomes)
    line = f"state {side} {end} {boolean(bit)} {source} {count} {decided} {boolean(done)} {state}\n"
    return line,frames,count


def cut_rows(c, a, b):
    x, y = Sweep(c.tx).end,Sweep(c.rx).end
    for i,(left,right) in enumerate([(a,b),(x,b),(x,b),(x,y),(x,y)], 1):
        ta,na,_ = snapshot(c.tx,c.preset,1,left,i>=4)
        tb,nb,_ = snapshot(c.rx,c.preset,2,right,i==5)
        yield f"round {i} {min(na,nb)} {abs(na-nb)}\n"
        yield ta
        yield tb
    yield from trace_rows(c)


def cut_cases():
    c = Case([(5,100),(1,500),(1,900),(33,100),(4,900)], [(3,900)] + frame(9))
    for i in range(48):
        yield c,min(i,44),47-i
    yield Case([], [(3,100)]),0,2
    yield Case([(2,100)],[]),1,0
    yield Case(frame(89,"O8"),frame(9,"O8",True,True),"O8"),5,77


def cuts():
    for c,a,b in cut_cases():
        yield c.line(f"cut/{a}/{b}"), "@1\n" + "".join(cut_rows(c,a,b))
    yield Case([],[]).line("cut/0/1"), "@1\nerror 0 1 cut\n"


def retry_rows(c,a,b):
    x,y = Sweep(c.tx).end,Sweep(c.rx).end
    for n,(u,v) in enumerate([(a,b),(x,b),(x,y),(x,y),(x,y)],2):
        _,left,ta = snapshot(c.tx,c.preset,1,u,n==6)
        _,right,tb = snapshot(c.rx,c.preset,2,v,n==6)
        why = ["ended" if n==6 else "round"]
        if n == 3:
            why += ["offset","capture","wire","preset","range","payload"]
        for reason in why:
            yield f"refuse {reason} {n} {u} {ta} {v} {tb} {min(left,right)} {abs(left-right)}\n"
    yield from trace_rows(c)


def retry_cases():
    yield Case(frame(35), [(2,900)] + frame(37, bad=True, low=True)),7,9
    yield Case(frame(58)+frame(60),frame(58)+frame(61)),44,44
    yield Case(frame(0,"O8",True), [(2,100)], "O8"), 4, 2
    yield Case([],[]),0,0
    yield Case([(1,100),(4,900)] + frame(45),frame(45)+[(2,0)]),5,0


def retries():
    for c,a,b in retry_cases():
        yield c.line(f"retry/{a}/{b}"), "@1\n" + "".join(retry_rows(c,a,b))


def workloads():
    yield "idle", Case([(2048,900)], [(2048,900)])
    frames = [r for byte in (85, 170, 0, 255) for r in frame(byte)]
    yield "adjacent", Case(frames, [(2,900)] + frames)
    yield "glitches", Case([(1,100),(3,900)]*12, [(2,900),(1,100),(3,900)]*8)
    yield "held", Case([(2048,100)], [(2048,100)])


def metrics(c, jump):
    sweeps = Sweep(c.tx), Sweep(c.rx)
    visits = sum(visited(w,c.preset,jump) for w in sweeps)
    changes = len(c.tx)+len(c.rx)
    votes = sum(len(v) for w in sweeps for _,v in trials(w,c.preset))
    a,b = (len(full(r,c.preset)) for r in [c.tx,c.rx])
    pending = abs(a-b)
    return f"counts {visits} {changes} {votes} {max(a,pending)} {pending} {b}\n"


def speeds():
    for _,c in workloads():
        for kind in ("ticks","jump"):
            yield c.line("count-"+kind), "@1\n"+metrics(c, kind=="jump")+"".join(trace_rows(c))


def team_rows(c, a, b, ident):
    yield f"capture {ident}\n"
    x, y = Sweep(c.tx).end, Sweep(c.rx).end
    cuts = [(min(x, a+i), min(y, b+i)) for i in range(3)] + [(x, y)]*3
    for n, (left, right) in enumerate(cuts, 1):
        tx, na, ta = snapshot(c.tx, c.preset, 1, left, n == 6)
        rx, nb, tb = snapshot(c.rx, c.preset, 2, right, n == 6)
        paired, pending = min(na, nb), abs(na-nb)
        yield f"round {n} {paired} {pending}\n"
        yield tx
        yield rx
        reasons = ["ended" if n == 6 else "round"]
        if n == 3:
            reasons += ["offset", "capture", "wire", "preset", "range", "payload", "evidence"]
        for why in reasons:
            yield f"refuse {why} {n+1} {left} {ta} {right} {tb} {paired} {pending}\n"
    yield from trace_rows(c)


def team_cases():
    split = Case([(5,100), (1,500), (1,900), (33,100), (4,900)],
                 [(2,900)] + frame(7, bad=True, low=True))
    quiet = Case([(15,900)], [(2,100)], "O8")
    yield (split, 2, 8), (quiet, 0, 1)
    held = Case([(40,100),(4,900)], [(4,900),(44,100)])
    yield (held, 2, 1), (quiet, 0, 1)
    pair = Case(frame(85,"O8") + frame(170,"O8"),
                [(1,100), (7,900)] + frame(85,"O8"), "O8")
    yield (pair, 5, 4), (Case([], [(50,900)]), 0, 0)
    mixed = Case([(5,900)] + frame(127), frame(127) + frame(10))
    yield (mixed, 49, 0), (split, 7, 46)


def teams():
    for first, second in team_cases():
        c, a, b = first
        d, x, y = second
        single = "@1\n" + "".join(team_rows(*first, 1))
        double = single + "".join(team_rows(*second, 2))
        more = d.line(f"pair/{x}/{y}")
        for order in ("forward", "reverse"):
            for slots in ("serial", 1, 2):
                yield c.line(f"team/{slots}/{order}/{a}/{b}"), single
            for slots in ("serial", 3, 4):
                line = c.line(f"team/{slots}/{order}/{a}/{b}").rstrip()
                yield f"{line} ; {more}", double
    for command, reason in [
        ("  team/5/forward/0/0 3 7 0 ||", "header"),
        ("team/1/normal/0/0 3 7 0 ||", "header"),
        ("team/1/forward/0/0 3 7 0 || ; pair/0/0 3 7 0 ||", "group"),
        ("team/3/forward/0/0 3 7 0 ||", "group"),
        ("team/2/forward/1/0 3 7 0 ||", "1 cut"),
        ("team/4/reverse/0/0 3 7 0 || ; pair/0/1 3 7 0 ||", "2 cut"),
        ("team/3/forward/0/0 3 7 0 || ; pair/0/0 3 7 0 | 1 1024 |", "2 1 2 level"),
        ("team/serial/reverse/0/0 3 7 0 || ;", "header"),
    ]:
        yield command+"\n", f"@1\nerror team {reason}\n"


def review_rows(c, arg):
    tx, rx = full(c.tx, c.preset), full(c.rx, c.preset)
    reports = list(echo_rows(c))
    if arg == "first":
        indices = [i for i,row in enumerate(reports)
                   if not row.startswith("echo ") or "true" in row]
        if not indices:
            yield f"clean {len(reports)}\n"
            return
        index = indices[0]
    else:
        index = int(arg)-1
    if index >= len(reports):
        yield "no frame\n"
        return
    yield reports[index]
    items = []
    for side,(frames,runs) in enumerate([(tx,c.tx), (rx,c.rx)], 1):
        if index < len(frames):
            frame = frames[index]
            yield f"frame {side} {frame.trial} {frame.start} {frame.tick} {frame.fields()}\n"
            votes = list(trials(Sweep(runs),c.preset))[frame.trial-1][1]
            items.append((side,frame,votes))
    for k in range(11):
        if len(items) == 2:
            (_,a,x),(_,b,y) = items
            flags = (x[k][3] != y[k][3],
                     any(0 < v[k][2] < 7 for v in (x,y)),
                     (k == 9 and (a.parity or b.parity)) or (k == 10 and (a.stop or b.stop)),
                     k == 0 and not 0 <= b.start-a.start <= c.delay)
            if not any(flags):
                continue
            yield f"inspect {k} " + " ".join(map(boolean, flags)) + "\n"
        for side,frame,_ in items:
            for row in proof(c,side,frame.trial,k):
                if row.startswith("first "):
                    break
                yield row


def reviews():
    remap = Case([(1,100),(3,900)] + frame(3)+frame(4), [(4,900)] + frame(3)+frame(6))
    split = Case([(5,100),(1,500),(1,900),(33,100),(4,900)], frame(0))
    changed = Case(split.tx, [(3,900),(4,100),(4,900),(32,100),(4,900)])
    for c in [*echo_cases(), changed, remap, Case([], []), Case(frame(12,"O8"),frame(9,"O8",True,True),"O8")]:
        yield c.line("review/first"), "@1\n" + "".join(review_rows(c, "first"))
    for arg in ("1", "2"):
        yield split.line(f"review/{arg}"), "@1\n" + "".join(review_rows(split, arg))
    sample = Case([(5,500),(7,100),(2,100),(1,500)], [])
    for t in (0,4,5,13,14,15):
        answer = "".join(sample_row(Sweep(sample.tx), t)) if t < 15 else "no sample\n"
        yield sample.line(f"sample/1/{t}"), "@1\n" + answer
    for cmd in ("review/0", "review/1/2", "sample/3/1"):
        yield sample.line(cmd), "@1\nerror 0 1 command\n"
