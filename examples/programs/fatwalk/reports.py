"""Decode tab-delimited records and cluster runs for the independent checks."""


def expand(runs):
    if runs == "-":
        return []
    parts = [tuple(map(int, item.split("+"))) for item in runs.split(",")]
    return [cluster for base, count in parts for cluster in range(base, base + count)]


def fields(text, kind):
    return [line.split("\t")[1:] for line in text.decode().split("\n")
            if line.startswith(kind + "\t")]


def records(text):
    return [line.split("\t") for line in text.decode().split("\n") if line and line[0].isdigit()]
