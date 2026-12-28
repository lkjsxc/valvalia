"""Build ordinary source units for the paired and provider-only experiments."""
from pathlib import Path
import re

import split

HERE = Path(__file__).resolve().parent
PROVIDERS = ("frame", "network", "scan")


def source(name):
    return (HERE / (name + ".vva")).read_text()


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError("expected one occurrence of " + old)
    return text.replace(old, new)


def ordinary(text):
    return text.split("\n", 2)[2]


def rename(text, owner, factory, new_owner, new_factory):
    names = {owner: new_owner, factory: new_factory}
    return re.sub(r"\b\w+\b", lambda m: names.get(m[0], m[0]), text)


def nonadjacent():
    text = change(source("frame"), "cleanup_with(key)", "cleanup_with(key, tail)")
    return change(text, "self.key.id - 1", "self.tail.id - self.key.id - 1")


def paired():
    chunks = [source("support")]
    for name in PROVIDERS:
        text = source(name)
        request = split.read(text)
        chunks.append(rename(ordinary(text), request.name, request.factory,
                             "Flat" + request.name, "flat_" + request.factory + "_new"))
        chunks.append(split.generate(request))
    chunks.append(rename(ordinary(nonadjacent()), "Frame", "frame", "Whole", "whole"))
    chunks.extend(source(name) for name in ("baseline", "clients", "handwritten"))
    return "\n".join(chunks)


# These requests never need a successful split to run their ordinary controls.
def blocked():
    text = source("frame")
    yield "changed", change(text, "self.key.id - 1", "self.data.id - 1"), "refused cleanup uses data"
    yield "required", change(text, "may_take(data)", "may_take(key)"), "refused required field key"
    yield "ends", nonadjacent(), "refused cleanup requires a declaration prefix"
    yield "layout", text + source("layout"), "refused observable layout"
    yield "invariant", source("invariant"), "refused whole-value invariant"
    yield "alias", text + source("alias"), "refused escaping alias"
    yield "partial", text + source("partial"), "refused partial construction"
    call = change(text, "self.key.log.set(self.key.log.get() * 10 + (self.key.id - 1));",
                  "record(self);")
    yield "helper", call + source("helper"), "unknown whole receiver passed on"


def isolated():
    chunks = [source("support"), "use std::marker::Invariant;"]
    for name, text, _ in blocked():
        if name == "invariant":
            chunks.append(ordinary(text))
            continue
        definition = rename(ordinary(text), "Frame", "frame", name.title(), "new_" + name)
        chunks.append(definition)
        if name in ("changed", "required", "ends", "helper"):
            chunks.append(f"""fn {name}() -> i32 {{
    let log = Cell::new(0i32);
    drop(new_{name}(piece(&log, 2), piece(&log, 3), piece(&log, 4)));
    log.get()
}}
""")
    return "\n".join(chunks)
