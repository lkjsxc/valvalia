#!/usr/bin/env python3
"""Regenerate examples/valvalia_com/content and pages.vva for the valvalia.com origin.

usage: python3 tools/valvalia-com.py [--compiler PATH] [--check]

--check regenerates in memory and fails if the committed output differs.

The compiler (default target/valvalia) verifies every tour program, IR export,
native run, interpreter parity and refusal twin before any page is written.
"""
import argparse
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from valvalia_com import build  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--compiler", default="target/valvalia")
    parser.add_argument("--check", action="store_true", help="compare instead of writing")
    arguments = parser.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    compiler = os.path.abspath(arguments.compiler)
    if not os.access(compiler, os.X_OK):
        raise SystemExit(f"compiler is not executable: {compiler}; run sh tools/bootstrap.sh first")
    site = build.generate(root, compiler, write=not arguments.check)
    if arguments.check:
        problems = site.stale()
        for problem in problems:
            print(problem, file=sys.stderr)
        if problems:
            raise SystemExit("valvalia.com content is stale; run python3 tools/valvalia-com.py")
        print("valvalia.com content is current")
    size = sum(len(text.encode("utf-8")) for text in site.files.values())
    routes = len([route for route in site.routes if route[0]])
    print(f"valvalia.com: {routes} routes, {len(site.files)} sealed files, {size} bytes, {len(site.search)} search sections")


if __name__ == "__main__":
    main()
