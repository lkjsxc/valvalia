"""A snapshot of every stop. Acting frames on returns precede the pop."""
from copy import deepcopy


def val(x):
    return "-" if x is None else str(x)


class Snapshot:
    def __init__(self, trace):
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

    def execute(self, commands):
        text = ""
        for command in commands:
            if command == "changes":
                text += "".join(self.changes)
            else:
                raise ValueError(command)
        return text


def session(label, trace, commands):
    return label, trace + "script\n" + "".join(c+"\n" for c in commands), Snapshot(trace).execute(commands)
