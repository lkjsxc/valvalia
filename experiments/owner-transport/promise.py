"""Advisory check of one caller fragment against a producer's numeric relations."""
from dataclasses import dataclass
import re

from reader import Answer, Claim, Reader, path


@dataclass(frozen=True)
class Relation:
    operation: int
    via: int
    candidate: int
    approved: str  # Producer's own .map text.


# Consume the entire caller input. No bodies, comments, macros or extra items.
NAME = r"([a-zA-Z_][a-zA-Z_0-9]*)"
FRAGMENT = re.compile(
    rf"owner_map {NAME} for {NAME}\({NAME}: {NAME}\) -> {NAME} =([^;]+);\s*"
    rf"#\[check_moves\(of = {NAME}, via = {NAME}, map = {NAME}\)\]\s*"
    rf"fn {NAME}\({NAME}: {NAME}\) -> {NAME};\s*", re.ASCII)


def product(unit, source, result, parameter, expression):
    """Read the tuple in result type order. Each source projection is available once."""
    tokens = iter(re.findall(r"[a-zA-Z_][a-zA-Z_0-9.]*|\S", expression, re.ASCII))
    remaining = {parameter + path(p): p for p in unit.shapes[source]}
    mapping = []

    def take(expected):
        if next(tokens, None) != expected:
            raise ValueError(f"expected {expected} in caller product")

    def visit(ty, out):
        if ty in unit.children:
            take("(")
            for i, child in enumerate(unit.children[ty]):
                if i:
                    take(",")
                visit(child, out + (i,))
            take(")")
        else:
            owner = next(tokens, None)
            if owner not in remaining:
                raise ValueError(f"invalid caller origin at out{path(out)}")
            mapping.append((out, remaining.pop(owner)))

    visit(result, ())
    if remaining or next(tokens, None) is not None:
        raise ValueError("caller product does not cover the two types")
    return tuple(mapping)


class Caller:
    """The reviewer provides the binding of local names to this closed unit's IDs."""

    def __init__(self, functions, types):
        self.functions = dict(functions)
        self.types = dict(types)
        self.reader = Reader()

    def check(self, admitted, fragment, relations):
        """One batch, one answer. Failures never return a successful subclaim."""
        return self.reader.evaluate(admitted, lambda unit: self._check(unit, fragment, relations))

    def _check(self, unit, fragment, relations):
        match = FRAGMENT.fullmatch(fragment)
        if not match:
            return Answer("refused", "expected one caller map and one requirement")
        (name, conversion, param, domain, result, expr, operation, via, used,
         candidate, _, argument, returned) = match.groups()
        if (name, conversion) != (used, via):
            return Answer("refused", "caller map and requirement disagree")
        source, target = self.types[domain], self.types[result]
        if target != self.types[argument] or target != self.types[returned]:
            return Answer("refused", "inconsistent caller signature")
        try:
            required = product(unit, source, target, param, expr)
        except ValueError as exc:
            return Answer("refused", str(exc))

        if not relations:
            return Answer("refused", f"missing relation for {candidate}")
        if len(relations) != 1:
            return Answer("refused", f"expected one relation for {candidate}, got {len(relations)}")
        offer = relations[0]
        if not isinstance(offer, Relation) or not isinstance(offer.approved, str):
            return Answer("refused", "invalid producer relation")
        for role, label, supplied, ty in (
            ("operation", operation, offer.operation, source),
            ("conversion", via, offer.via, target),
            ("candidate", candidate, offer.candidate, target),
        ):
            number = self.functions[label]
            if unit.names.get(label) != number or unit.functions[number][1] != ty:
                return Answer("refused", f"changed interface for {label}")
            if type(supplied) is not int or supplied != number:
                return Answer("refused", f"{role} {label} requires #{number}, got #{supplied}")

        # Numeric identities match. Check the submitted map and both routes on
        # the bodies. Only the caller can approve the resulting conversion.
        answer = unit.compare(Claim(operation, via, candidate), offer.approved)
        if answer.verdict != "accepted":
            return answer
        for (q, expected), (out, got) in zip(required, answer.mapping, strict=True):
            if out != q or expected != got:
                return Answer("refused", f"{via} out{path(q)} caller input{path(expected)} "
                              f"producer input{path(got)}")
        return answer
