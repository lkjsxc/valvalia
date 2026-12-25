#!/usr/bin/env python3
"""Which type owns each library method, taken from Rust's own documentation.

  library-owners.py derive HTML   print library-owners.tsv from the `html` directory of rust-docs 1.101.0
  library-owners.py write         write src/resolve/library_owners.vva from library-owners.tsv
  library-owners.py check         fail unless that file is what `write` gives
  library-owners.py rust RUSTC    ask rustc whether each row is the owner's own, and no other owner's

The documentation is https://static.rust-lang.org/dist/2026-12-24/rust-docs-1.101.0-x86_64-unknown-linux-gnu.tar.xz,
SHA-256 55e7ec0ccd9b87d898077717ed8486b3641bdc87249170727905b13d29a4f10c. Only stable methods are rows: rustc
passes over an unstable one and takes the trait's. Methods of `Box<[T]>` on the slice page are left out.
"""
import os, re, subprocess, sys, tempfile
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE = os.path.join(ROOT, 'tools/library-owners.tsv')
SOURCE = os.path.join(ROOT, 'src/resolve/library_owners.vva')
PAGES = {'str': 'primitive.str', 'String': 'string/struct.String', 'Vec': 'vec/struct.Vec',
         'slice': 'primitive.slice', 'array': 'primitive.array'}
COUNTS = {'str': 85, 'String': 44, 'Vec': 57, 'slice': 137, 'array': 5}
VARIANT = {'str': 'Str', 'String': 'String', 'Vec': 'Vec', 'slice': 'Slice', 'array': 'Array'}


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.zone = self.section = self.heading = None
        self.classes, self.block, self.text, self.since, self.rows = [], '', '', '', []

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        classes = (attributes.get('class') or '').split()
        if tag == 'h2' and attributes.get('id'): self.zone = attributes['id']
        if self.zone != 'implementations': return
        if tag == 'section':
            self.section, self.classes, self.text, self.since = True, classes, '', ''
        if self.section and tag == 'span' and 'since' in classes: self.since = attributes.get('title') or ''
        if self.section and tag in ('h3', 'h4') and 'code-header' in classes: self.heading = tag
        if self.rows and 'stab' in classes and 'unstable' in classes: self.rows[-1]['unstable'] = True

    def handle_data(self, data):
        if self.heading: self.text += data

    def handle_endtag(self, tag):
        if tag == self.heading:
            self.heading, line = None, ' '.join(self.text.split())
            if 'impl' in self.classes: self.block = line
            elif 'method' in self.classes:
                self.rows.append({'name': re.search(r'\bfn (\w+)', line)[1], 'line': line, 'block': self.block,
                                  'stable': 'Stable since' in self.since, 'unstable': False})
        if tag == 'section': self.section = None


def form(line):
    rest = line[re.search(r'\bfn \w+', line).end():]
    if rest.startswith('<'):
        depth = 0
        for at, letter in enumerate(rest):
            depth += (letter == '<') - (letter == '>' and rest[at - 1] != '-')
            if depth == 0: rest = rest[at + 1:]; break
    found = re.match(r"\( ?(&(?:'\w+ )?(mut )?)?(?:mut )?self\b(?:: ([^,)]*))?", rest)
    if not found: return 'associated'
    if found[3]:
        if found[3].startswith('Box<'): return 'boxed'
        lent = re.fullmatch(r"&mut &'a (mut )?\[T\]", found[3])
        if not lent: raise SystemExit('unknown receiver: ' + line)
        return 'lent-mutable' if lent[1] else 'lent'
    return 'mutable' if found[2] else 'shared' if found[1] else 'value'


def elements(block):
    if re.search(r'\bfor\b', block): raise SystemExit('unknown block: ' + block)
    if '[u8]' in block: return 'byte'
    if '[[T; N]]' in block or 'Vec<[T; N]' in block: return 'array'
    if 'MaybeUninit<T>' in block: return 'uninit'
    return 'any'


def derive(root):
    rows = []
    for owner, page in PAGES.items():
        parser = Page()
        with open(os.path.join(root, 'std', page + '.html'), encoding='utf8') as file: parser.feed(file.read())
        for row in parser.rows:
            if owner == 'slice' and re.match(r'impl<.*?> Box<', row['block']): continue
            if row['stable'] == row['unstable']: raise SystemExit(f'stability of {owner}::{row["name"]} is unclear')
            if row['stable']: rows.append((owner, row['name'], form(row['line']), elements(row['block'])))
    return rows


def table():
    with open(TABLE, encoding='utf8') as file:
        rows = [tuple(line.rstrip('\n').split('\t')) for line in file if not line.startswith('#')]
    for owner, count in COUNTS.items():
        found = [row[1] for row in rows if row[0] == owner]
        if len(found) != count or len(set(found)) != count: raise SystemExit(f'{owner} has {len(found)} rows, not {count}')
    if len(rows) != sum(COUNTS.values()): raise SystemExit('a row has an unknown owner')
    return rows


def generate(rows):
    camel = lambda word: ''.join(part.capitalize() for part in word.split('-'))
    out = [HEAD]
    for owner in COUNTS:
        groups = {}
        for row in rows:
            if row[0] == owner: groups.setdefault(row[2:], []).append(row[1])
        out.append(f'        Owner::{VARIANT[owner]} => match name {{\n')
        for (receiver, items), names in sorted(groups.items()):
            line = '           '
            for at, name in enumerate(sorted(names)):
                word = (' | ' if at else ' ') + f'"{name}"'
                if len(line) + len(word) > 116: out.append(line + '\n'); line = '               '
                line += word
            out.append(f'{line} =>\n                (Form::{camel(receiver)}, Elements::{camel(items)}),\n')
        out.append('            _ => return None,\n        },\n')
    return ''.join(out) + TAIL


HEAD = '''//! Generated by tools/library-owners.py from Rust 1.101.0's documentation. Do not edit.
//!
//! The type that Rust declares each method of text and sequences on. The file or
//! the trait in which the library writes a body does not decide this. A row without
//! a body in the library still counts: where Rust takes that method, the call is
//! refused by name instead of running a trait's method.

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Owner { Str, String, Vec, Slice, Array }

/// How the method takes its receiver. `Lent` is `self: &mut &[T]`, and
/// `LentMutable` is `self: &mut &mut [T]`.
#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Form { Value, Shared, Mutable, Lent, LentMutable, Boxed, Associated }

/// The elements for which the method exists. `Uninit` is MaybeUninit.
#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Elements { Any, Byte, Array, Uninit }

/// One row. Its fields are private, so only `member` makes one.
#[derive(Clone, Copy)]
pub(crate) struct Member { form: Form, elements: Elements }

impl Member {
    pub(crate) fn form(&self) -> Form { self.form }
    pub(crate) fn elements(&self) -> Elements { self.elements }
}

/// The row of a method that Rust declares on this type itself.
pub(crate) fn member(owner: Owner, name: &str) -> Option<Member> {
    let (form, elements) = match owner {
'''
TAIL = '''    };
    Some(Member { form, elements })
}
'''


def rust(rustc, rows):
    """A path sees only what the type itself has, without its dereferences and, here, without any trait."""
    types = {'str': 'str', 'String': 'String', 'Vec': 'Vec<{}>', 'slice': '[{}]', 'array': '[{}; 3]'}
    fill = {'any': 'u32', 'byte': 'u8', 'array': '[u32; 2]', 'uninit': 'std::mem::MaybeUninit<u32>'}
    lines, expected = ['#![no_implicit_prelude]', '#![allow(warnings)]', 'extern crate std;',
                       'use std::{string::String, vec::Vec, boxed::Box, primitive::*};', 'fn main() {}'], {}
    own = {(row[0], row[1]) for row in rows}
    for owner, name, receiver, items in rows:
        kind = types[owner].format(fill[items])
        lines.append(f'fn p{len(lines)}() {{ let _ = <{kind}>::{name}; }}')
        expected[len(lines)] = (True, f'{owner}::{name}')
        for holder in {'str': ['String'], 'slice': ['Vec', 'array']}.get(owner, []):
            if (holder, name) in own: continue
            lines.append(f'fn p{len(lines)}() {{ let _ = <{types[holder].format(fill[items])}>::{name}; }}')
            expected[len(lines)] = (False, f'{holder}::{name}')
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, 'owners.rs')
        with open(path, 'w', encoding='utf8') as file: file.write('\n'.join(lines) + '\n')
        found = subprocess.run([rustc, '--edition', '2021', '--error-format', 'short', '--emit', 'metadata', '-o',
                                os.path.join(directory, 'out'), path], capture_output=True, text=True).stderr
    absent = {int(line) for line in re.findall(r'^[^\n]*?owners\.rs:(\d+):\d+: error\[E0599\]', found, re.M)}
    other = {code for code in re.findall(r'error\[(E\d+)\]', found)} - {'E0599', 'E0277', 'E0282', 'E0283', 'E0284'}
    wrong = [name for line, (own_member, name) in expected.items() if own_member == (line in absent)]
    if other or wrong or not absent: raise SystemExit(f'rustc disagrees: {wrong[:20]} {sorted(other)}\n{found[-600:]}')
    yes = sum(own_member for own_member, _ in expected.values())
    print(f'library owners: complete, rustc agrees that {yes} rows are the type\'s own and {len(expected) - yes} are not')


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else ''
    if command == 'derive' and len(sys.argv) == 3:
        print('# owner, method, receiver, elements; from tools/library-owners.py derive')
        for row in derive(sys.argv[2]): print('\t'.join(row))
    elif command == 'write':
        with open(SOURCE, 'w', encoding='utf8') as file: file.write(generate(table()))
    elif command == 'check':
        with open(SOURCE, encoding='utf8') as file: text = file.read()
        if text != generate(table()): raise SystemExit('src/resolve/library_owners.vva is not what tools/library-owners.tsv gives')
        print(f'library owners: complete, {len(table())} rows match the generated source')
    elif command == 'rust' and len(sys.argv) == 3: rust(sys.argv[2], table())
    else: raise SystemExit(__doc__)


main()
