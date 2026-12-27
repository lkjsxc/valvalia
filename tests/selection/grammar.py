"""Finite method lookup experiments. No compiler or oracle inputs."""

from dataclasses import dataclass
from itertools import combinations, product

INTS = ("u16", "i32")
SLOTS = ("-", "*", "A", "N", "!")
HEADS = ("", "&", "&&", "W", "&W", "&&W")
RECEIVERS = [(depth, shape, suffix)
             for shape, suffix, depth in product(("W", ""), ("u16", ""), range(3))]
RECEIVERS += [(0, "W&", "u16"), (1, "W&", "u16")]


@dataclass(frozen=True)
class Row:
    name: str
    source: str
    args: tuple
    library: bool = False

    @property
    def grammar(self):
        return self.name.split("-")[0]


def record(mask, left, right, depth, suffix):
    out = ["struct W<T> { v: T }", "trait A {}"]
    for bit, ty in enumerate(INTS):
        if mask & (1 << bit):
            out.append(f"impl A for {ty} {{}}")
    out += ["trait Num {}", "impl<T: A> Num for T {}",
            "trait Pick { fn pick(self) -> i32; }",
            "trait Other { fn pick(self) -> i32; }"]
    for k, slot in enumerate((left, right), 1):
        if slot == "-":
            continue
        param = {"A": "T: A", "N": "T: Num"}.get(slot, "T")
        for name, value in [("Pick", k)] + ([("Other", k + 2)] if slot == "!" else []):
            out.append(f"impl<{param}> {name} for {'&'*k}W<T> {{ fn pick(self) -> i32 {{ {value} }} }}")
    out.append(f"fn probe() -> i32 {{ ({'&'*depth}W {{ v: 4{suffix} }}).pick() }}")
    return "\n".join(out) + "\n"


def pair(headers, borrowed, receiver):
    arg = "&self" if borrowed else "self"
    out = ["struct W<T> { v: T }", "trait A {} impl A for u16 {}",
           "trait N {} impl<T: A> N for T {}", f"trait P {{ fn pick({arg}) -> usize; }}"]
    for k, (head, bound) in enumerate(headers, 1):
        ty = head.replace("W", "W<T>") if "W" in head else head + "T"
        param = "T" if not bound else "T: " + bound
        out.append(f"impl<{param}> P for {ty} {{ fn pick({arg}) -> usize {{ {k} }} }}")
    depth, shape, suffix = receiver
    expr = "4" + suffix
    if shape:
        expr = "W { v: " + ("&" if shape == "W&" else "") + expr + " }"
    out.append(f"fn probe() -> usize {{ ({'&'*depth}{expr}).pick() }}")
    return "\n".join(out) + "\n"


PLACES = {
    "bare": ("T", "x"),
    "record": ("W<T>", "W { v: x }"),
    "option": ("Option<T>", "Some(x)"),
    "tuple": ("(T,)", "(x,)"),
    "box": ("W<T>", "Box::new(W { v: x })"),
}
# Declarations and the obligation of the first method. The solver below
# works on sets of types, independently of how the bounds are spelled.
RULES = {
    "direct": ("trait A {} impl A for u16 {}", "T: A", ""),
    "nested": ("trait A {} impl A for u16 {}\ntrait N {} impl<T: A> N for T {}", "T: N", ""),
    "none": ("trait A {} impl A for bool {}\ntrait N {} impl<T: A> N for T {}", "T: N", ""),
    "two": ("trait A {} impl A for u8 {} impl A for u16 {}\ntrait N {} impl<T: A> N for T {}", "T: N", ""),
    "clash": ("trait A {} impl A for u16 {}\ntrait B {} impl B for u8 {}", "T: A + B", ""),
    "meet": ("trait A {} impl A for u8 {} impl A for u16 {}\ntrait B {} impl B for u8 {} impl B for i32 {}\n"
             "trait N {} impl<T: A + B> N for T {}", "T: N", ""),
    "projection": ("trait Id { type O; } impl<T> Id for T { type O = T; }\ntrait A {} impl A for u16 {}",
                   "T", " where <T as Id>::O: A"),
    "inoption": ("trait A {} impl A for Option<u16> {}\ntrait N {} impl<T> N for T where Option<T>: A {}", "T: N", ""),
    "intuple": ("trait A {} impl A for (u16,) {}\ntrait N {} impl<T> N for T where (T,): A {}", "T: N", ""),
    "float": ("trait A {} impl A for f32 {}\ntrait N {} impl<T: A> N for T {}", "T: N", ""),
}


def literal(place, rule, different, use):
    head, expr = PLACES[place]
    decl, param, where = RULES[rule]
    out = ["struct W<T> { v: T }"] if place in ("record", "box") else []
    out.append(decl)
    for first in (True, False):
        name, arg = ("First", "self") if first else ("Next", "&self")
        result = "type Out; fn pick(" + arg + ") -> Self::Out;" if different else f"fn pick({arg}) -> usize;"
        out.append(f"trait {name} {{ {result} }}")
        ty = ("u8" if first else "u16") if different else "usize"
        assoc = f"type Out = {ty}; " if different else ""
        value = 1 if first else (300 if different else 2)
        out.append(f"impl<{param if first else 'T'}> {name} for {head}{where if first else ''} {{ "
                   f"{assoc}fn pick({arg}) -> {ty} {{ {value} }} }}")
    number = "4.0" if rule == "float" else "4"
    if use.startswith("typed"):
        number += use[5:]
    later = f"let _y: {use[4:]} = x; " if use.startswith("late") else ""
    out.append(f"fn probe() -> usize {{ let x = {number}; let r = ({expr}).pick(); {later}r as usize }}")
    return "\n".join(out) + "\n"


def leakage(nested, shift):
    bounds = "A + std::ops::Neg" if shift else "A + B"
    out = ["trait A {} impl A for u16 {}"]
    if not shift:
        out.append("trait B {} impl B for u8 {}")
    if nested:
        out.append(f"trait N {{}} impl<T: {bounds}> N for T {{}}")
        bounds = "N"
    out.extend(["trait First { fn go(self) -> usize; }",
                f"impl<T: {bounds}> First for T {{ fn go(self) -> usize {{ 9 }} }}",
                "trait Next { fn go(&self) -> usize; }"])
    if shift:
        out.extend(["impl<T> Next for T { fn go(&self) -> usize { 2 } }",
                    "fn probe() -> usize { let x = 65535; x.go(); if (x << 1) > 65535 { 3 } else { 4 } }"])
    else:
        out.extend(["impl Next for u16 { fn go(&self) -> usize { 1 } }",
                    "impl Next for i32 { fn go(&self) -> usize { 2 } }",
                    "fn probe() -> usize { 4.go() }"])
    return "\n".join(out) + "\n"


def rows():
    for i, args in enumerate(product(range(4), SLOTS, SLOTS, range(4), ("", *INTS))):
        yield Row(f"method-{i:04}", record(*args), args)
    headers = combinations(product(HEADS, ("", "A", "N")), 2)
    for i, args in enumerate(product(headers, (False, True), RECEIVERS)):
        yield Row(f"impl-{i:04}", pair(*args), args)
    for place, rule, different in product(PLACES, RULES, (False, True)):
        a, b = ("f32", "f64") if rule == "float" else ("u16", "u8")
        for use in ("open", "typed"+a, "typed"+b, "late"+a, "late"+b):
            args = place, rule, different, use
            name = f"literal-{place}-{rule}-{'out' if different else 'same'}-{use}"
            yield Row(name, literal(*args), args, place in ("option", "box") or rule == "inoption")
    for nested, shift in product((False, True), repeat=2):
        name = f"leak-{'nested' if nested else 'direct'}-{'shift' if shift else 'clash'}"
        yield Row(name, leakage(nested, shift), (nested, shift), shift)
