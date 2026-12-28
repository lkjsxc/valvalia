"""Compute independent reference strings using decimal and Chudnovsky."""
from decimal import Decimal, localcontext
from pathlib import Path


def references(places):
    with localcontext() as ctx:
        ctx.prec = places + 55
        e = Decimal(1).exp()
        term = Decimal(1)
        total = Decimal(13591409)
        for k in range(1, places//14 + 5):
            term *= -((6*k-5)*(2*k-1)*(6*k-1))
            term /= k**3 * 10939058860032000
            total += term * (13591409 + 545140134*k)
        pi = 426880 * Decimal(10005).sqrt() / total
        return {name: format(x, "f")[:places+2] for name, x in (("e", e), ("pi", pi))}


if __name__ == "__main__":
    for name, text in references(2000).items():
        (Path(__file__).parent / "fixtures" / (name+".txt")).write_text(text+"\n")
    print("complete 2/2 constants")
