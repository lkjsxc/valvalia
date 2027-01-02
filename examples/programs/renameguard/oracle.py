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
    previous = None
    explanation = []
    fault, rejected, applied = None, False, 0
    for line in script.splitlines():
        if line in ("schedule serial", "schedule pair", "schedule reverse"):
            answer += "ok\n"
            continue
        if line in ("inject stale", "inject duplicate", "inject content",
                    "inject route", "inject dependency"):
            fault = line.split()[1]
            answer += "ok\n"
            continue
        if line == "slots":
            n = len(summaries(text))
            answer += f"slots {document} {revision} {applied} {(n+1)//2} {n//2}\n"
            continue
        if line == "explain":
            answer += "".join(explanation) if explanation else "no conflict\n"
            continue
        if line.startswith("preview "):
            explanation.clear()
            request += 1
            tag = f"{document} {revision} {request}"
            report, new = preview(text, line[8:], tag, explanation)
            if not report.startswith("error"):
                if fault:
                    error = {"stale": "reply-stale" if rejected else "replay",
                             "content": "reply-content", "duplicate": "reply-slot",
                             "route": "reply-content", "dependency": "reply-content"}[fault]
                    if fault in ("route", "dependency") and not available(text, new, fault):
                        error = "inject"
                    report, new = f"error {error}\n", None
                    if fault == "stale":
                        rejected = False
                    fault = None
                    explanation.clear()
                elif report.startswith("conflict"):
                    rejected = True
            pending = None if new is None else (tag, text, new)
            answer += f"request {tag}\n" + report
            continue
        if line.startswith("replace "):
            new, err = replace(text, line[8:])
            if err:
                answer += err
                continue
            history.append(text)
            previous, text = text, new
            pending = None
            revision += 1
            applied = 0
            explanation.clear()
            line = "state"
        if line.startswith("apply "):
            if pending is None or pending[:2] != (line[6:], text):
                answer += "error stale\n"
                continue
            history.append(text)
            previous = text
            text = pending[2]
            pending = None
            revision += 1
            applied = request
            explanation.clear()
            line = "state"
        if line == "undo":
            if not history:
                answer += "error history\n"
                continue
            previous = text
            text = history.pop()
            pending = None
            revision += 1
            applied = 0
            explanation.clear()
            line = "state"
        if line == "reopen":
            history.clear()
            pending = None
            document += 1
            revision = 0
            applied = 0
            explanation.clear()
            line = "state"
        if line == "review":
            if pending:
                answer += f"review {pending[0]}\n" + session(pending[2], "tokens\nnames\nexport")
            else:
                answer += "no preview\n"
            continue
        if line == "audit":
            answer += audit(text, previous)
            continue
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


def context(names, number):
    a = names[number]
    owner = "external\n" if a.identity.startswith("?") else names[int(a.identity)].row()
    return a.row() + "owner " + owner


def preview(text, args, tag, explanation):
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
    conflicts = [i for i in names if names[i].identity != proposed[i].identity]
    if conflicts:
        explanation.append(f"conflicts {tag} {len(conflicts)}\n")
        for number in conflicts:
            old, new = names[number], proposed[number]
            t = old.token
            explanation.append(f"conflict {number} {t.line} {t.column} {t.word} {old.identity} "
                               f"{old.path} {new.identity} {new.path}\n")
        explanation.append("old " + context(names, conflicts[0]))
        explanation.append("new " + context(proposed, conflicts[0]))
        return explanation[1], None
    report = f"preview {len(changes)}\n"
    for t, new in changes:
        report += f"edit {t.number} {t.start} {t.end} {t.word} {new}\n"
    return report, after


def available(text, new, fault):
    # The first worker receives the even-numbered functions from zero.
    for (_, deps), *_ in summaries(new or text)[::2]:
        if fault == "dependency" and deps:
            return True
    if fault == "route":
        import ast
        functions = [f for f in ast.parse(text).body if isinstance(f, ast.FunctionDef)]
        return any(isinstance(n, (ast.arg, ast.Name, ast.FunctionDef)) and n is not f
                   for f in functions[::2] for n in ast.walk(f))
    return False


def summaries(text):
    import ast
    root = ast.parse(text)
    tokens = scan(text)
    names = resolve(text)
    by_pos = {(t.line, t.column - 1): t for t in tokens}
    result = []
    for node in root.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        head = by_pos[node.lineno, node.col_offset]
        end = next(t for t in tokens if t.line == node.end_lineno and
                   t.column - 1 + len(t.word) == node.end_col_offset)
        body = text[head.start:end.end]
        rows = [a for n, a in names.items() if head.number + 1 < n <= end.number]
        deps = {(a.token.word, a.identity) for a in rows if a.path.endswith("/0")}
        size = (24 + len(body) + sum(16 + len(w) for w, _ in deps)
                + sum(24 + 8 * len(a.path.split("/")) for a in rows))
        nested = sum(isinstance(n, ast.FunctionDef) for n in ast.walk(node))
        result.append(((body, deps), (head.start, head.number), end.number-head.number+1,
                       nested, sum(a.role == "bind" for a in rows), node.name, size))
    return result


def audit(text, previous):
    before = summaries(previous) if previous is not None else []
    now = summaries(text)
    hits = rebased = retained = 0
    for a, b in zip(before, now):
        if a[0] == b[0]:
            hits += 1
            retained += b[3]
            if a[1] != b[1]:
                rebased += b[2]
    total, sites, size = [sum(f[k] for f in now) for k in (3, 4, 6)]
    middle = now[len(now)//2][5] if now else "-"
    return (f"index {total} {sites} {middle} {retained}\n"
            f"cache {len(now)-hits} {hits} {rebased} {size}\n")


def replace(text, args):
    import ast
    number, encoded = args.split(" ", 1)
    block = ast.parse(text).body
    if not number.isdecimal() or not 1 <= int(number) <= len(block):
        return None, "error statement\n"
    statement = block[int(number) - 1]
    fragment = encoded.replace("|", "\n")
    try:
        if len(ast.parse(fragment).body) != 1:
            return None, "error statement\n"
    except SyntaxError as e:
        return None, f"error syntax {e.lineno} {e.offset}\n"
    lines = text.split("\n")
    lines[statement.lineno - 1:statement.end_lineno] = [fragment]
    return "\n".join(lines), None
