"""Generate an ordinary owner from a small, closed provider declaration."""
import argparse
from dataclasses import dataclass
from pathlib import Path
import re


class Stop(Exception):
    """No transformation for either a contradicted claim or an unsupported input."""


@dataclass(frozen=True)
class Request:
    name: str
    lifetimes: tuple
    fields: tuple
    take: str
    prefix: tuple
    body: str
    factory: str


# Tokenize the whole fragment. No skipped comments, strings, macros, raw names
# or cfg. Punctuation in a type is retained when rendering a declaration.
TOKEN = re.compile(r"\s+|[A-Za-z_]\w*|\d+|'[a-z_]+|->|.", re.ASCII)
IDENT = re.compile(r"[A-Za-z_]\w*", re.ASCII)


def read(text):
    if not text.isascii() or "//" in text or "/*" in text:
        raise Stop("unknown syntax outside the provider grammar")
    matches = [m for m in TOKEN.finditer(text) if not m[0].isspace()]
    words = [m[0] for m in matches]

    def original(start):
        if pos == start:
            return ""
        return text[matches[start].start():matches[pos-1].end()]

    if {"repr", "size_of", "align_of", "fields", "offset_of"} & set(words):
        raise Stop("refused observable layout")
    if '"' in text:
        raise Stop("unknown quoted expression")
    if {"Invariant", "sealed", "holds"} & set(words):
        raise Stop("refused whole-value invariant")
    if "pub" in words:
        raise Stop("refused visible representation")
    if "return" in words or "?" in words:
        raise Stop("refused partial construction")
    if any(words[i:i+2] == ["->", "&"] for i in range(len(words))):
        raise Stop("refused escaping alias")

    pos = 0

    def peek():
        return words[pos] if pos < len(words) else ""

    def get():
        nonlocal pos
        if not peek():
            raise Stop("unknown incomplete declaration")
        pos += 1
        return words[pos-1]

    def expect(*seq):
        for token in seq:
            if get() != token:
                raise Stop(f"unknown expected {token} at token {pos}")

    def name():
        token = get()
        if not IDENT.fullmatch(token):
            raise Stop(f"unknown name at token {pos}")
        return token

    def names(close):
        items = []
        while peek() != close:
            items.append(name())
            if peek() != close:
                expect(",")
        expect(close)
        return tuple(items)

    def regions():
        expect("<")
        values = []
        while peek() != ">":
            region = get()
            if not region.startswith("'"):
                raise Stop("unknown type parameter")
            values.append(region)
            if peek() != ">":
                expect(",")
        expect(">")
        return tuple(values)

    def fields(close):
        pairs = []
        while peek() != close:
            key = name()
            expect(":")
            start = pos
            while peek() not in (",", close):
                token = get()
                if not IDENT.fullmatch(token) and token not in ("<", ">", "&", *lifetimes):
                    raise Stop("unknown field type")
            pairs.append((key, original(start)))
            if peek() == ",":
                get()
        expect(close)
        return tuple(pairs)

    expect("#", "[", "may_take", "(")
    take = name()
    expect(")", "]", "#", "[", "cleanup_with", "(")
    prefix = names(")")
    expect("]", "struct")
    owner = name()
    lifetimes = regions()
    expect("{")
    layout = fields("}")
    keys = tuple(k for k, _ in layout)
    if len(set(keys)) != len(keys) or "cleanup" in keys or take not in keys:
        raise Stop("refused invalid field request")
    if not prefix:
        raise Stop("unknown empty receiver")
    if keys[:len(prefix)] != prefix:
        raise Stop("refused cleanup requires a declaration prefix")
    if take in prefix:
        raise Stop(f"refused required field {take}")
    expect("impl", "Drop", "for", owner)
    if regions() != ("'_",) * len(lifetimes):
        raise Stop("unknown receiver parameters")
    expect("{", "fn", "drop", "(", "&", "mut", "self", ")", "{")
    start = pos
    while peek() != "}":
        token = get()
        if token == "self":
            if peek() != ".":
                raise Stop("unknown whole receiver passed on")
            expect(".")
            field = name()
            if field not in prefix:
                raise Stop(f"refused cleanup uses {field}")
        elif token in ("{", "!", "#", "Self", owner, "&", ":", "|"):
            raise Stop("unknown cleanup expression")
    body = original(start)
    expect("}", "}", "fn")
    factory = name()
    if regions() != lifetimes:
        raise Stop("unknown constructor parameters")
    expect("(")
    if fields(")") != layout:
        raise Stop("refused incomplete constructor parameters")
    expect("->", owner)
    if regions() != lifetimes:
        raise Stop("unknown constructor result")
    expect("{", owner, "{")
    if names("}") != keys:
        raise Stop("refused constructor differs from declaration order")
    expect("}")
    if peek():
        raise Stop("unknown additional provider code")
    return Request(owner, lifetimes, layout, take, prefix, body, factory)


def generate(request):
    r = request
    inner = r.name + "Cleanup"
    n = len(r.prefix)
    rest = r.fields[n:]

    def params(values):
        return "<" + ", ".join(values) + ">" if values else ""

    all_args = params(r.lifetimes)
    used = {w for _, ty in r.fields[:n] for w in TOKEN.findall(ty)}
    regions = [x for x in r.lifetimes if x in used]
    inner_args = params(regions)
    outer = (("cleanup", inner + inner_args),) + rest

    def declaration(fields):
        return ", ".join(f"{key}: {ty}" for key, ty in fields)

    arguments = ", ".join(r.prefix)
    other = ", ".join(key for key, _ in rest)
    return f"""struct {inner}{inner_args} {{ {declaration(r.fields[:n])} }}
impl Drop for {inner}{params(["'_"] * len(regions))} {{
    fn drop(&mut self) {{ {r.body} }}
}}
struct {r.name}{all_args} {{ {declaration(outer)} }}
fn {r.factory}{all_args}({declaration(r.fields)}) -> {r.name}{all_args} {{
    {r.name} {{ cleanup: {inner} {{ {arguments} }}, {other} }}
}}
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    try:
        print(generate(read(parser.parse_args().source.read_text())), end="")
    except Stop as error:
        parser.error(str(error))
