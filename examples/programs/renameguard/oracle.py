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
    tokens = scan(text)
    for line in script.splitlines():
        if line == "tokens":
            answer += "".join(t.row() for t in tokens)
        elif line == "export":
            answer += f"bytes {len(text)}\n{text}\n"
        elif line:
            answer += "error command\n"
    return answer
