"""A snapshot of every stop. Acting frames on returns precede the pop."""
from copy import deepcopy


def val(x):
    return "-" if x is None else str(x)


class Snapshot:
    def __init__(self, trace):
        self.names = trace.splitlines()[0].split()[1:]
        self.states = [[[] for _ in range(8)]]
        self.actors = [None]
        self.events = [None]
        self.changes = [""]
        for pos, row in enumerate(trace.splitlines()[1:], 1):
            t, line, kind, *args = row.split()
            t = int(t)
            self.events.append((t, int(line), kind, *args))
            state = deepcopy(self.states[-1])
            stack = state[t]
            old = new = None
            if kind == "enter":
                stack.append((pos, args[0], {}))
            if kind == "set":
                name, number = args
                old = stack[-1][2].get(name)
                new = int(number)
                stack[-1][2][name] = new
            self.actors.append(stack[-1])
            self.changes.append(f"event {pos} frame {stack[-1][0]} {val(old)} -> {val(new)}\n")
            if kind == "return":
                stack.pop()
            self.states.append(state)

    def position(self, k):
        if k == 0:
            return "stop 0\n"
        t, line, *_ = self.events[k]
        return f"stop {k} thread {t} line {line} actor {self.actors[k][0]}\n"

    def show(self, k, t):
        stack = self.states[k][t]
        text = f"thread {t} depth {len(stack)}\n"
        for ident, fn, local in reversed(stack):
            bindings = "".join(f" {key}={local[key]}" for key in sorted(local))
            text += f"frame {ident} {fn}{bindings}\n"
        return text

    def forest(self, t, names):
        enters, exits = [], {}
        for k, e in enumerate(self.events[1:], 1):
            if e[0] == t and e[2] == "enter":
                earlier = self.states[k-1][t]
                enters.append((len(earlier), k, e[3], earlier[-1][0] if earlier else 0))
            elif e[0] == t and e[2] == "return":
                exits[self.actors[k][0]] = k
        if names:
            return "names" + "".join(" "+e[2] for e in enters) + "\n"
        text = f"roots {sum(d == 0 for d, *_ in enters)}\n"
        for _, pos, name, parent in sorted(enters):
            text += f"call {pos} {name} {exits.get(pos, '-')} parent {parent}\n"
        return text

    def steps(self, k, t, mode, direction):
        candidates = range(k+1, len(self.states)) if direction == "+" else range(k-1, 0, -1)
        for j in candidates:
            depth = len(self.states[j][t]) - len(self.states[k][t])
            if self.events[j][0] == t and (mode == "step" or depth < int(mode == "over")):
                return j
        return None

    def matches(self, k, t, rules):
        thread, line, *_ = self.events[k]
        _, name, values = self.actors[k]
        if thread != t or (name, line) not in rules:
            return False
        cond = rules[name, line]
        return not cond or values.get(cond[0]) == int(cond[1])

    def writes(self, key):
        thread, frame, name = key
        hits = []
        for i, e in enumerate(self.events[1:], 1):
            if e[0] == thread and e[2:4] == ("set", name) and self.actors[i][0] == frame:
                if self.states[i-1][thread][-1][2] != self.states[i][thread][-1][2]:
                    hits.append(i)
        return hits

    def execute(self, commands):
        watch = None
        rules = {}
        t = 0
        k = 0
        text = ""
        for command in commands:
            op, *args = command.split()
            if op == "seek" and len(args) == 1:
                if args[0].isdigit() and int(args[0]) < len(self.states):
                    k = int(args[0])
                    text += self.position(k)
                else:
                    text += "bad seek\n"
            elif op in ("back", "next"):
                candidate = k + (1 if op == "next" else -1)
                if 0 <= candidate < len(self.states):
                    k = candidate
                    text += self.position(k)
                else:
                    text += "miss\n"
            elif op == "thread":
                if 0 <= int(args[0]) < 8:
                    t = int(args[0])
                    text += f"selected {t}\n"
                else:
                    text += "bad thread\n"
            elif op in ("step", "over", "out"):
                target = self.steps(k, t, op, args[0])
                if target is None:
                    text += "miss\n"
                else:
                    k = target
                    text += self.position(k)
            elif op in ("break", "clear"):
                name, line, *cond = args
                key = name, int(line)
                if name not in self.names or not 0 < int(line) <= 999999 or (cond and cond[0] not in self.names):
                    text += "bad breakpoint\n"
                elif op == "break":
                    rules[key] = cond
                    text += "set\n"
                elif key in rules:
                    del rules[key]
                    text += "cleared\n"
                else:
                    text += "miss\n"
            elif op == "continue":
                ahead = args[0] == "+"
                hits = [i for i in range(1, len(self.states)) if (i>k if ahead else i<k)
                        and self.matches(i, t, rules)]
                if hits:
                    k = min(hits) if ahead else max(hits)
                    text += self.position(k)
                else:
                    text += "miss\n"
            elif op in ("watch", "last"):
                fid, name = int(args[0]), args[1]
                if name not in self.names or fid not in [f[0] for f in self.states[k][t]]:
                    text += "bad watch\n"
                elif op == "watch":
                    watch = t, fid, name
                    text += f"watch {fid} {name}\n"
                else:
                    hits = [i for i in self.writes((t, fid, name)) if i <= k]
                    text += self.changes[hits[-1]] if hits else "miss\n"
            elif op == "find":
                if watch is None or watch[0] != t:
                    text += "bad watch\n"
                else:
                    forward = args[0] == "+"
                    hits = [i for i in self.writes(watch) if (i > k if forward else i < k)]
                    if hits:
                        k = hits[0] if forward else hits[-1]
                        text += self.position(k) + self.changes[k]
                    else:
                        text += "miss\n"
            elif op == "index":
                text += f"index {args[0]}\n" if args[0].isdigit() and int(args[0]) > 0 else "bad index\n"
            elif op == "replay":
                text += "replay\n"
            elif op == "where":
                text += self.position(k)
            elif op in ("names", "tree"):
                text += self.forest(int(args[0]), op == "names")
            elif op == "show":
                who = int(args[0])
                text += self.show(k, who) if 0 <= who < 8 else "bad thread\n"
            elif command == "changes":
                text += "".join(self.changes)
            else:
                text += "bad command\n"
        return text


def session(label, trace, commands):
    return label, trace + "script\n" + "".join(c+"\n" for c in commands), Snapshot(trace).execute(commands)


def batches(raw, commands, uninterrupted):
    # Fold one numbered delivery at a time. The expected final source is
    # supplied separately to prevent the generator accepting its own cuts.
    head, config, *lines = raw.splitlines()
    identity = config.split()[1]
    accepted, report, seq = [], "", 1
    generation, pending = 1, None
    while lines:
        if lines[0] == "reopen":
            lines.pop(0)
            seq, accepted = 1, []
            generation += 1
            report += "reopened\n"
            continue
        if lines[0] == "deliver":
            lines.pop(0)
            if pending is None:
                report += "no delivery\n"
                continue
            epoch, n, group, error, offset = pending
            pending = None
            if epoch != generation or n != seq:
                report += f"rejected {n} {len(accepted)+1} reply\n"
            elif error:
                report += f"rejected {n} {offset} {error}\n"
            else:
                seq += 1
                accepted.extend(group)
                report += f"accepted {n} {len(accepted)}\n"
            continue
        action, tag, n = lines.pop(0).split()
        n = int(n)
        group = []
        while lines and lines[0].split()[0] not in {"batch", "hold", "deliver", "reopen"}:
            group.append(lines.pop(0))
        offset = len(accepted)+1
        error = None
        if tag != identity:
            error = "recording"
        elif n != seq:
            error = "sequence"
        else:
            for i, line in enumerate(group):
                parts = line.split()
                if len(parts) > 3 and parts[3] not in head.split()[1:]:
                    error, offset = "event", offset+i
                    break
                try:
                    Snapshot("\n".join([head]+accepted+group[:i+1]))
                except IndexError:
                    error, offset = "empty", offset+i
                    break
        if action == "hold" and error in (None, "empty"):
            if pending is None:
                pending = generation, n, group, error, offset
                report += f"held {n}\n"
            else:
                report += "busy\n"
        elif error:
            report += f"rejected {n} {offset} {error}\n"
        else:
            accepted.extend(group)
            seq += 1
            report += f"accepted {n} {len(accepted)}\n"
    if [head]+accepted != uninterrupted.splitlines():
        raise ValueError("batch oracle changed trace")
    return ("batch", raw+"script\n"+"\n".join(commands)+"\n",
            report + Snapshot(uninterrupted).execute(commands))
