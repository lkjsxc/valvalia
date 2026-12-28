#!/usr/bin/env python3
"""Ask rustc to prove every shared library implementation, under its own bounds.

The native gate compares a location-independent digest. This witness is the
only step that refreshes it. Local types and traits have no Rust counterpart.
New names must be classified before this script can accept them.
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SCANNER = Path(__file__).resolve().parents[1] / 'tools/library-impls.pl'
TABLE = Path('tools/library-impls.tsv')

LOCAL_TYPES = {
    'antivalue': 'Be Le Place Later',
    'arena': 'Handle TestKind',
    'cell': 'Borrowed',
    'char': 'CharErrorKind',
    'duration': 'FloatSecsErrorKind',
    'float_text': 'Big ParseFailure',
    'fmt': 'ArgumentKind',
    'hash_map': 'Pair Slot TryReserveErrorKind DrainLoan',
    'http_policy': 'Policy',
    'io': 'RawTerminal',
    'http_server': 'Phase Drain',
    'iter': 'Present Successful Items',
    'json': 'Value Error',
    'linked_list': 'Rest',
    'net': 'AddrKind',
    'ordered_map': 'MergedKeys Pair Node',
    'process_model': 'Event MapEvent',
    'regex': 'CaptureMatches CaptureNames Error Match Matches Split',
    'regex_program': 'Range Node Frame Span Step',
    'regex_search': 'State Job',
    'regex_syntax': 'Token Scan',
    'str': 'InvalidUtf8 FloatErrorKind',
    'string': 'FromUtf16ErrorKind',
    'timers': 'Deadline',
    'unnoticed': 'End Verdict',
}

LOCAL_TRAITS = set("""
ArrayMap ArrayPaths BoolSelect ByteAscii CharMethods CharPaths CheckedArithmetic Concat
DoubleEndedIteratorExt DoubleFunctions DoublePrecision Drawn ErrorMessage EuclidArithmetic
Field CollectSplice FinishSplice GroupStep IntegerArithmetic IntegerBits IntegerBytes1
IntegerBytes16 IntegerBytes2 IntegerBytes4 IntegerBytes8 IntegerDistance IntegerPower
IntegerRadix IntegerRangeStep IterSource IteratorAggregate IteratorExt Join Member NumericInput
ParseInteger Pattern SaturatingArithmetic ScalarOrder ScalarPartialOrder ScalarPattern
SequencePrefix SignedIntegerArithmetic SignedIntegerMagnitude SingleFunctions SinglePrecision
SliceAsciiTrim SliceClone SliceCopy SliceGroups SliceIndex SliceIterMut SliceParts SlicePaths
SlicePermute SliceSearch SliceSort SliceSplitSource SliceViews SplitAsciiWhitespaceSource
StringText TextIndex TextPaths TextPiece TextView ThreadScope Try UnsignedIntegerArithmetic
UnsignedIntegerMultiples UnsignedIntegerOffsets VecAccess VecAccessMut VecClear VecContains
VecDedup VecExtend VecExtract VecMutate VecPaths VecRemove VecReshape VecResize VecSort
VecSortBy VecSortByKey VecSortUnstable
""".split())

SHARED_TRAITS = set("""
Add AddAssign AsMut AsRef Binary BitAnd BitAndAssign BitOr BitOrAssign BitXor
BitXorAssign Borrow BorrowMut BuildHasher Clone Copy Debug Default Deref DerefMut
Display Div DivAssign DoubleEndedIterator Drop Eq Error ExactSizeIterator Extend
From FromIterator FromStr FusedIterator Hash Hasher Index IndexMut Into IntoIterator
Iterator LowerHex Mul MulAssign Neg Not Octal Ord PartialEq PartialOrd Product
RangeBounds Rem RemAssign Shl ShlAssign Shr ShrAssign Sub SubAssign Sum ToOwned
ToString TryFrom TryInto UpperHex Write
""".split())

STRING_ITERS = set("""
Bytes CharIndices Chars EncodeUtf16 EscapeDefault Lines MatchIndices Matches
RMatchIndices RMatches RSplit RSplitN RSplitTerminator Split SplitAsciiWhitespace
SplitInclusive SplitN SplitTerminator SplitWhitespace
""".split())

IMPORTS = """
use std::error::Error;
use std::io::ErrorKind;
use std::cmp::{Ordering,Reverse};
use std::num::{FpCategory, IntErrorKind};
use std::borrow::{Borrow,BorrowMut,Cow};
use std::cell::*;
use std::collections::{BinaryHeap,BTreeMap,BTreeSet,HashMap,HashSet,LinkedList,TryReserveError,VecDeque};
use std::convert::Infallible;
use std::fmt::{Arguments,Binary,Debug,Display,Formatter,LowerHex,Octal,UpperHex,Write};
use std::hash::{Hash,Hasher,BuildHasher,BuildHasherDefault,DefaultHasher,RandomState};
use std::iter::{Sum, Product, FusedIterator};
use std::marker::PhantomData;
use std::num::{NonZeroUsize,ParseIntError,ParseFloatError,TryFromIntError};
use std::net::*;
use std::ops::*;
use std::rc::{Rc,Weak};
use std::str::{FromStr,ParseBoolError,Utf8Error};
use std::string::{FromUtf8Error,FromUtf16Error};
use std::time::{Duration,TryFromFloatSecsError};
use std::char::{ParseCharError,CharTryFromError,TryFromCharError};
use std::array::TryFromSliceError;
"""

COLLECTIONS = dict(ordered_map='btree_map', ordered_set='btree_set', hash_map='hash_map',
                   hash_set='hash_set', linked_list='linked_list', binary_heap='binary_heap',
                   vec_deque='vec_deque')
COLLECTION_ITERS = set("""
PeekMut ExtractIf Iter IterMut Keys Values ValuesMut IntoIter IntoKeys IntoValues Drain
Union Intersection Difference SymmetricDifference Range
""".split())
ITERATORS = set("""
Successors FromFn RepeatWith OnceWith Empty Enumerate Take Skip Zip Chain Cycle Map
TakeWhile Scan Filter FilterMap SkipWhile MapWhile StepBy Fuse RepeatN Repeat Inspect
Copied Cloned Rev
""".split())


def scan(mode):
    return subprocess.check_output(['perl', SCANNER, mode], text=True)


def split_generic(header):
    if not header.startswith('<'):
        return '', header
    depth = 0
    for i, ch in enumerate(header):
        if ch == '<':
            depth += 1
        elif ch == '>' and header[i - 1] != '-':
            depth -= 1
            if not depth:
                return header[:i + 1], header[i + 1:].strip()
    raise ValueError(header)


def parts(text):
    """Split at top-level commas, preserving tuple, projection and callable types."""
    depth = start = 0
    for i, ch in enumerate(text):
        if ch in '<([':
            depth += 1
        if ch in '>)]' and text[i - 1] != '-':
            depth -= 1
        if not depth and ch == ',':
            yield text[start:i].strip()
            start = i + 1
    if depth:
        raise ValueError(text)
    if text[start:].strip():
        yield text[start:].strip()


def param_name(param):
    return param.split(':')[0].removeprefix('const ')


def derive(trait, target):
    name, _, args = target.partition('<')
    if not args:
        return '', trait, name
    params, names = [], []
    for param in parts(args[:-1]):
        ident = param_name(param)
        names.append(ident)
        if name != 'PhantomData' and not param.startswith(("'", 'const ')):
            if name in STRING_ITERS and ident == 'P':
                param += ': Pattern + ' + trait
            elif ':' in param:
                raise ValueError('review derived bounds on ' + target)
            else:
                param += ': ' + trait
        params.append(param)
    return '<' + ', '.join(params) + '>', trait, name + '<' + ', '.join(names) + '>'


def headers():
    for row in scan('--headers').splitlines():
        path, line, kind, header = row.split('\t')
        module = Path(path).stem
        params, rest = split_generic(header)
        trait, sep, target = rest.partition(' for ')
        if not sep or not trait or not target:
            raise ValueError(row)
        where = f'{path}:{line}'
        if kind == 'derive':
            for part in parts(trait):
                yield module, where, *derive(part, target)
        else:
            yield module, where, params, trait, target


def paths(text):
    names = {
        'prelude::': '', 'str::ParseIntError': 'ParseIntError',
        'str::ParseFloatError': 'ParseFloatError', 'hash_map::TryReserveError': 'TryReserveError',
        'duration::': 'std::time::', 'io_values::': 'std::io::', 'range::': 'std::ops::',
        'BTreeMap': 'BTreeMap', 'BTreeSet': 'BTreeSet', 'Option': 'Option',
        'Result': 'Result', 'String': 'String', 'binary_heap::BinaryHeap': 'BinaryHeap',
        'vec_deque::VecDeque': 'VecDeque',
    }
    for old, new in names.items():
        text = text.replace('crate::' + old, new)
    return text.replace('crate::', 'std::')


def rust_types(module, params, trait, target):
    """Reconstruct the Rust names of the exposed types and their state objects."""
    name = target.partition('<')[0]
    params, trait, target = map(paths, (params, trait, target))
    if module == 'error' and trait == 'Error':
        trait = 'std::error::Error'
    if module == 'fmt' and target == 'Error':
        target = 'std::fmt::Error'
    if module == 'io_values':
        target = re.sub(r'^(ErrorKind|Error|IoSlice)', r'std::io::\1', target)
    if module in COLLECTIONS and name in COLLECTION_ITERS:
        target = 'std::collections::' + COLLECTIONS[module] + '::' + target
    if module == 'sequence':
        if name == 'Splice':
            target = target.replace("Splice<'a, T, I>", "Splice<'a, I>")
        if name in ('Drain', 'Splice', 'ExtractIf'):
            target = 'std::vec::' + target
        if name.startswith(('Chunk', 'RChunk', 'Split', 'SliceSplit', 'RSplit', 'Windows')):
            target = 'std::slice::' + target.replace('SliceSplit', 'Split')
    if module == 'slice' and name == 'IterMut':
        target = 'std::slice::' + target
    if module == 'iter':
        if name in ('FlattenState', 'PeekableState'):
            target = 'std::iter::' + name.removesuffix('State') + '<I>' + target.partition('>')[2]
            # IntoIterator declares IntoIter: Iterator<Item = Self::Item>.
            target = target.replace('IntoIter = J>', 'IntoIter = J, Item = <J as Iterator>::Item>')
        elif name in ('IntoIter', 'ArrayIntoIter', 'OptionIter', 'Iter'):
            path = {'IntoIter': 'vec', 'ArrayIntoIter': 'array',
                    'OptionIter': 'option', 'Iter': 'slice'}[name]
            target = f'std::{path}::' + target.replace('ArrayIntoIter', 'IntoIter').replace('OptionIter', 'IntoIter')
        elif name in ITERATORS:
            target = 'std::iter::' + target
    if module == 'string' and name == 'Drain':
        target = 'std::string::' + target
    if module == 'char' and name == 'Escape':
        for variant in ('EscapeDefault', 'EscapeDebug', 'EscapeUnicode'):
            yield params, trait, 'std::char::' + variant
        return
    if module == 'unicode' and name == 'CaseMapping':
        for variant in ('ToLowercase', 'ToUppercase'):
            yield params, trait, 'std::char::' + variant
        return
    if module == 'str' and name in STRING_ITERS:
        target = 'std::str::' + target
    if module == 'hash_map' and name == 'ExtractIf':
        target = target.replace(', S, F>', ', F>')
    if module == 'hash_map' and name == 'IterMut':
        # valvalia borrows the map including its hasher.
        if not target.endswith(', S>'):
            raise ValueError(target)
        target = target[:-4] + '>'
    if module == 'ordered_map' and name == 'ExtractIf':
        # Rust retains the range. valvalia resolves it to node indices.
        params = params[:-1] + ', R: RangeBounds<IR>>'
        target = target.replace(', F>', ', R, F>')
    yield params, trait, target


def bare(trait):
    return trait.split('<')[0].split('::')[-1]


def helper_index(rows):
    """Index the actual helper impls. Reject new shapes we cannot expand."""
    helpers = {name: [] for name in ('IntegerRangeStep', 'NumericInput', 'TextPiece',
                                      'Pattern', 'ScalarPattern')}
    for module, where, params, trait, target in rows:
        name = bare(trait)
        if name in helpers:
            helpers[name].append((module, params, trait, target))
    for name, implementations in helpers.items():
        if not implementations:
            raise ValueError('missing library implementations for ' + name)
    return helpers


def expand(helpers, params, trait, target):
    """Substitute local helper impls for bounds absent from Rust's public API."""
    if 'IntegerRangeStep' in params:
        if params != '<T: IntegerRangeStep>' or '<T>' not in target:
            raise ValueError((params, target))
        for _, args, bound, item in helpers['IntegerRangeStep']:
            if args or bound != 'IntegerRangeStep':
                raise ValueError((args, bound, item))
            yield '', trait, target.replace('<T>', f'<{item}>')
    elif 'NumericInput' in params:
        if params != f'<A: NumericInput<{target}>>' or '<A>' not in trait:
            raise ValueError((params, trait, target))
        for _, args, bound, item in helpers['NumericInput']:
            if bound != 'NumericInput<T>' or (args, item) not in (
                ('<T>', 'T'), ("<'a, T: Copy>", "&'a T")
            ):
                raise ValueError((args, bound, item))
            yield '', trait.replace('<A>', '<' + item.replace("'a ", '').replace('T', target) + '>'), target
    elif 'TextPiece' in params:
        if params != '<T: TextPiece>' or '<T>' not in trait:
            raise ValueError((params, trait))
        for _, args, bound, item in helpers['TextPiece']:
            if args not in ('', "<'a>") or bound != 'TextPiece':
                raise ValueError((args, bound, item))
            yield args, trait.replace('<T>', '<' + item + '>'), target
    elif 'Pattern' in params:
        if params not in ("<'a, P: Pattern>", "<'a, P: Pattern + ScalarPattern>",
                          "<'a, P: Pattern + Clone>") or ' P>' not in target:
            raise ValueError((params, target))
        patterns = helpers['Pattern']
        if 'ScalarPattern' in params:
            scalar = {(args, item) for _, args, _, item in helpers['ScalarPattern']}
            patterns = [p for p in patterns if (p[1], p[3]) in scalar]
            if len(patterns) != len(scalar):
                raise ValueError('review the intersection of Pattern and ScalarPattern')
        for _, args, bound, item in patterns:
            if args not in ('', '<const N: usize>', '<F: FnMut(char) -> bool>') or bound != 'Pattern':
                raise ValueError((args, bound, item))
            if 'Clone' in params:
                args = args.replace('bool>', 'bool + Clone>')
            generic = "<'a, " + args[1:] if args else "<'a>"
            yield generic, trait, target.replace(' P>', ' ' + item + '>')
    else:
        yield params, trait, target


def obligation(line, params, trait, target):
    """Require the asserted trait without assuming it in the outer function.

    Put the self type and trait arguments in both signatures, so Rust infers
    the lifetimes implied by well-formed input types. Instantiate the nested
    function explicitly to avoid lifetime shortening at its call site.
    """
    target, _, condition = target.partition(' where ')
    explicit = []

    def anonymous(match):
        name = "'_ref" + str(len(explicit))
        explicit.append(name)
        return '&' + name + ' ' if match[0].startswith('&') else name

    def lifetimes(text):
        return re.sub(r"&\s*(?!\s*')|'_", anonymous, text)

    trait = lifetimes(trait)
    target = lifetimes(target)
    declarations = explicit + list(parts(params[1:-1]))
    names = [param_name(param) for param in declarations]
    predicates = [condition] if condition else []
    predicates.extend(name + ': ' + name for name in names if name.startswith("'"))
    # A projected reference is not a function input. Its pointee must still
    # outlive the reference for the projection to be well formed.
    if "Item = &'a T" in params:
        predicates.append("T: 'a")
    types = [target]
    if '<' in trait:
        types.extend(parts(trait[trait.index('<') + 1:-1]))
    args = ', '.join(f'v{i}: &{ty}' for i, ty in enumerate(types))
    passed = ', '.join('v' + str(i) for i in range(len(types)))
    generics = '<' + ', '.join(declarations) + '>' if declarations else ''
    ids = '::<' + ', '.join(names) + '>' if names else ''
    before = ' where ' + ', '.join(predicates) if predicates else ''
    after = before + ', ' if predicates else ' where '
    return (f'fn r{line}{generics}({args}){before} {{ '
            f'fn need{generics}({args}){after}{target}: {trait} {{}} need{ids}({passed}); }}')


def generate():
    rows = list(headers())
    helpers = helper_index(rows)
    lines = IMPORTS.splitlines()
    locations = {}
    local = 0
    for module, where, params, trait, target in rows:
        name = bare(trait)
        if name in LOCAL_TRAITS or target.partition('<')[0] in LOCAL_TYPES.get(module, '').split():
            local += 1
            continue
        if name not in SHARED_TRAITS:
            raise ValueError(f'{where} unclassified trait {trait}')
        start = len(lines)
        for rust in rust_types(module, params, trait, target):
            for variant in expand(helpers, *rust):
                line = len(lines) + 1
                locations[line] = f'{where} impl{params} {trait} for {target}'
                lines.append(obligation(line, *variant))
        if len(lines) == start:
            raise ValueError(f'{where} no witness for {trait} for {target}')
    if not locations:
        raise ValueError('empty witness')
    return '\n'.join(lines) + '\n', locations, len(rows) - local, local


def prove(rustc, source, locations):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'library_impls.rs'
        path.write_text(source)
        result = subprocess.run([rustc, '--edition=2021', '--crate-type=lib', '-Awarnings',
                                 '--error-format=short', '--emit=metadata', path, '-o', path.with_suffix('.rmeta')],
                                stderr=subprocess.PIPE, text=True)
    if result.returncode:
        for line in result.stderr.splitlines():
            site = re.search(r'library_impls\.rs:(\d+):', line)
            if site and int(site[1]) in locations:
                print(locations[int(site[1])], file=sys.stderr)
            print(line, file=sys.stderr)
        sys.exit(result.returncode)


def prove_absences(rustc):
    """Check each negative row at the trait obligation, with a valid control."""
    file = Path('src/elaborate/where_predicates.vva')
    text = file.read_text()
    body = re.search(r'^fn absent_shared\(.*?^}', text, re.M | re.S)[0]
    lines = body.splitlines()
    if lines[1].strip() != 'matches!((receiver, name, referent),' or lines[-2:] != ['    )', '}']:
        raise ValueError('review the shape of absent_shared')
    actual = subprocess.check_output([rustc, '--version'], text=True).split()[1]
    seen = set()
    item = r'"\$(std::\w+::\w+)"'
    pattern = re.compile(r'\(' + ', '.join([item] * 3) + r'\) // rustc (\S+) (E0277)')
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'absence.rs'
        for i, line in enumerate(lines[2:-2]):
            row = line.strip()
            if i and row.startswith('| '):
                row = row[2:]
            elif i:
                raise ValueError(line)
            found = pattern.fullmatch(row)
            if not found:
                raise ValueError(line)
            target, trait, inner, version, error = found.groups()
            if actual != version or row in seen:
                raise ValueError(f'review {line} with rustc {actual}')
            seen.add(row)
            for argument in ['str', inner]:
                path.write_text(f"fn require<'a, T: {trait}<&'a {argument}>>() {{}}\n"
                                f"fn probe() {{ require::<{target}>(); }}\n")
                result = subprocess.run([rustc, '--edition=2021', '--crate-type=lib', '-Awarnings',
                                         '--error-format=short', '--emit=metadata', path,
                                         '-o', path.with_suffix('.rmeta')], capture_output=True, text=True)
                failed = [msg for msg in result.stderr.splitlines() if ': error' in msg]
                if argument == 'str':
                    if result.returncode:
                        sys.exit(result.stderr)
                elif (result.returncode != 1 or len(failed) != 1 or
                      not re.search(r'absence\.rs:2:\d+: error\[' + error + r'\]', failed[0])):
                    sys.exit(f'expected {error} at the demand for {row}\n{result.stderr}')
                else:
                    print(f'checked {target}: {trait}<&{inner}> refused by rustc {version} {error}')
    if not seen:
        raise ValueError('no negative implementations checked')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rustc', nargs='?', default='rustc')
    parser.add_argument('--update', action='store_true', help='refresh the native gate after success')
    args = parser.parse_args()
    before = scan('--digest')
    source, locations, shared, local = generate()
    prove(args.rustc, source, locations)
    prove_absences(args.rustc)
    if scan('--digest') != before:
        sys.exit('library implementations changed during the witness')
    if args.update:
        TABLE.write_text(before)
    scan('--check')
    print(f'ok library impls ({shared} shared, {local} local, {len(locations)} Rust obligations, 0 surplus)')


if __name__ == '__main__':
    main()
