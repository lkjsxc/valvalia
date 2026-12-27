"""Reproducible speed fixtures, including an optional unconditioned instance."""
import itertools
import random


def pigeons(holes):
    rows = [list(range(i*holes+1, (i+1)*holes+1)) for i in range(holes+1)]
    binary = [[-a, -b] for column in zip(*rows)
              for a, b in itertools.combinations(column, 2)]
    return holes*(holes+1), rows + binary


def random3(seed):
    rng = random.Random(seed)
    clauses = [[i*rng.choice([-1, 1]) for i in rng.sample(range(1, 151), 3)]
               for _ in range(640)]
    return 150, clauses


def incomplete():
    """One missing exclusion permits two pigeons to share a hole."""
    n, clauses = pigeons(5)
    # Put the exception first so the positive phase can find it directly.
    clauses.remove([-1, -6])
    return n, clauses
