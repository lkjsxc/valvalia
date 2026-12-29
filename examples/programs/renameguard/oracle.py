"""Only the fixtures use Python's own tokenizer and compiler front end."""
import io
import tokenize
from dataclasses import dataclass


@dataclass
class Token:
    number: int
    start: int
    end: int
    line: int
    column: int
    depth: int
    word: str

    def row(self):
        return (f"token {self.number} {self.start} {self.end} {self.line} "
                f"{self.column} {self.depth} {self.word}\n")


def scan(text):
    result = []
    starts = [0]
    for line in text.splitlines(True):
        starts.append(starts[-1] + len(line))
    depth = 0
    for t in tokenize.generate_tokens(io.StringIO(text).readline):
        if t.type == tokenize.INDENT:
            depth += 1
        if t.type == tokenize.DEDENT:
            depth -= 1
        if t.type in (tokenize.NAME, tokenize.NUMBER, tokenize.OP):
            row, col = t.start
            base = starts[row - 1]
            result.append(Token(len(result) + 1, base + col, base + t.end[1],
                                row, col + 1, depth, t.string))
    return result


def session(text, script):
    answer = ""
    document, revision, request = 1, 0, 0
    pending = None
    history = []
    for line in script.splitlines():
        if line.startswith("preview "):
            request += 1
            tag = f"{document} {revision} {request}"
            report, new = preview(text, line[8:])
            pending = None if new is None else (tag, text, new)
            answer += f"request {tag}\n" + report
            continue
        if line.startswith("apply "):
            if pending is None or pending[:2] != (line[6:], text):
                answer += "error stale\n"
                continue
            history.append(text)
            text = pending[2]
            pending = None
            revision += 1
            line = "state"
        if line == "undo":
            if not history:
                answer += "error history\n"
                continue
            text = history.pop()
            pending = None
            revision += 1
            line = "state"
        if line == "reopen":
            history.clear()
            pending = None
            document += 1
            revision = 0
            line = "state"
        if line == "state":
            answer += f"state {document} {revision}\n"
            continue
        if line.startswith("inspect "):
            names = resolve(text)
            sel = select(names, line[8:])
            if sel is None:
                answer += "error selector\n"
            else:
                answer += f"selected {sel.token.number} {sel.token.word} {sel.identity}\n"
                answer += "".join(a.row() for a in names.values() if a.identity == sel.identity)
            continue
        if line == "names":
            answer += "".join(a.row() for a in resolve(text).values())
            continue
        if line == "tokens":
            answer += "".join(t.row() for t in scan(text))
        elif line == "export":
            answer += f"bytes {len(text)}\n{text}\n"
        elif line:
            answer += "error command\n"
    return answer


@dataclass
class Address:
    token: Token
    role: str
    identity: str
    path: str

    def row(self):
        t = self.token
        return (f"name {t.number} {t.line} {t.column} {self.role} {t.word} "
                f"{self.identity} {self.path} {t.start}\n")


def resolve(text):
    """Associate AST occurrences with symbol tables by lexical position."""
    import ast
    import symtable
    root = ast.parse(text)
    table = symtable.symtable(text, "<test>", "exec")
    tokens = scan(text)
    positions = {(t.line, t.column - 1): t for t in tokens}
    scopes = {0: table}
    parent = {}
    sites = {}
    first = {}

    def record(t, scope, bind):
        sites[t.number] = (scope, bind)
        if bind:
            first.setdefault((scope, t.word), str(t.number))

    def visit(node, scope):
        if isinstance(node, ast.FunctionDef):
            t = tokens[positions[node.lineno, node.col_offset].number]
            record(t, scope, True)
            children = [c for c in scopes[scope].get_children()
                        if c.get_lineno() == t.line and c.get_name() == node.name]
            assert len(children) == 1
            scopes[t.number] = children[0]
            parent[t.number] = scope
            scope = t.number
        if isinstance(node, (ast.Name, ast.arg)):
            record(positions[node.lineno, node.col_offset], scope,
                   isinstance(node, ast.arg) or isinstance(node.ctx, ast.Store))
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(root, 0)
    result = {}
    for t in tokens:
        if t.number not in sites:
            continue
        scope, bind = sites[t.number]
        path = [scope]
        while scope:
            owner = scopes[scope]
            if t.word in owner.get_identifiers() and owner.lookup(t.word).is_local():
                break
            scope = parent[scope]
            path.append(scope)
        result[t.number] = Address(t, "bind" if bind else "read",
                                   first.get((scope, t.word), "?" + t.word),
                                   "/".join(map(str, path)))
    return result


def select(names, offset):
    if offset.isdecimal():
        return next((a for a in names.values() if a.token.start <= int(offset) < a.token.end), None)


def preview(text, args):
    import keyword
    import re
    names = resolve(text)
    plan = {}
    words = args.split()
    if not words or len(words) % 2:
        return "error command\n", None
    for offset, target in zip(words[::2], words[1::2]):
        selected = select(names, offset)
        if not selected:
            return "error selector\n", None
        if selected.identity.startswith("?"):
            return "error external\n", None
        if not re.fullmatch("[a-z][a-z0-9_]*", target) or keyword.iskeyword(target):
            return "error target\n", None
        if selected.identity in plan:
            return "error repeated\n", None
        plan[selected.identity] = target
    changes = [(a.token, plan[a.identity]) for a in names.values()
               if a.identity in plan and a.token.word != plan[a.identity]]
    after = text
    for t, new in reversed(changes):
        after = after[:t.start] + new + after[t.end:]
    if len(after) > 8192:
        return "error size\n", None
    try:
        proposed = resolve(after)
    except SyntaxError as e:
        assert "duplicate argument" in e.msg
        return f"error duplicate {e.lineno} {e.offset}\n", None
    assert names.keys() == proposed.keys()
    for number, old in names.items():
        new = proposed[number]
        if old.identity != new.identity:
            t = old.token
            return (f"conflict {number} {t.line} {t.column} {t.word} {old.identity} "
                    f"{old.path} {new.identity} {new.path}\n"), None
    report = f"preview {len(changes)}\n"
    for t, new in changes:
        report += f"edit {t.number} {t.start} {t.end} {t.word} {new}\n"
    return report, after
