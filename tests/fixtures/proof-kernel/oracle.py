"""Check C1 on paired arithmetic over two independent 64-bit observations.

The oracle considers the complete integer domain by eliminating the second
word separately in each residue class of the first one. It derives lines
from direct Python evaluations of the emitted syntax. Its solver is first
compared with brute force over all assignments in a smaller domain.
"""
import gzip
import hashlib
import itertools
import math
import operator
from pathlib import Path
import random
import sys

MAX = 2**64-1
COMPARE = {'<': operator.lt, '<=': operator.le, '>': operator.gt,
           '>=': operator.ge, '==': operator.eq, '!=': operator.ne}
NEG = {'<': '>=', '<=': '>', '>': '<=', '>=': '<', '==': '!=', '!=': '=='}
PRIMITIVES = ['"()" unit', '"bool" bool', '"i32" int 32 signed',
              '"i64" int 64 signed', '"usize" int 64 unsigned',
              '"u8" int 8 unsigned', '"f64" f64']
MODES = [
    ('requires','param:0','param:1','p0:x','p1:y'),
    ('requires','param_len:0','param_owned_len:1','p0:x.len()','p1:y.len()'),
    ('ensures','param:0','result','p0:x','result'),
    ('ensures','param_owned_len:0','result_owned_len','p0:x.len()','result.len()'),
    ('ensures','param_len:0','result_len','p0:x.len()','result.len()'),
]

def feasible(rows,maximum):
    # Each row is a*x + b*y <= d. Let x=m*t+r. m is a multiple of
    # all nonzero b, hence each rounded y bound is affine in integer t.
    m=math.lcm(*(abs(b) for a,b,d in rows if b))
    for r in range(m):
        lower,upper=[(0,0)],[(0,maximum)]
        limits=[]
        for a,b,d in rows:
            n=d-a*r
            if b>0:
                upper.append((-a*m//b,n//b))
            elif b<0:
                lower.append((-a*m//b,-((-n)//b)))
            else:
                limits.append((a*m,n))
        for k,p in lower:
            for h,q in upper:
                limits.append((k-h,q-p))
        lo,hi=0,(maximum-r)//m
        for coef,limit in limits:
            if coef>0:
                hi=min(hi,limit//coef)
            elif coef<0:
                lo=max(lo,-((-limit)//coef))
            elif limit<0:
                hi=-1
        if lo<=hi:
            x=m*lo+r
            y=max(k*lo+p for k,p in lower)
            assert 0<=x<=maximum and 0<=y<=maximum
            assert all(a*x+b*y<=d for a,b,d in rows)
            return x,y
    return None

def evaluate(spec,x,y):
    nodes,mode=spec
    _,xnode,ynode,_,_=MODES[mode]
    vals=[]
    for n in nodes:
        if n==xnode:
            v=x
        elif n==ynode:
            v=y
        elif n.startswith('usize:'):
            v=int(n[6:])
        elif n.startswith('not:'):
            v=not vals[int(n[4:])]
        else:
            op,code,i,j=n.split(':')
            assert op=='binary'
            a,b=vals[int(i)],vals[int(j)]
            if code=='+':
                v=a+b
            elif code=='-':
                v=a-b
            else:
                diff=a-b
                relation=code
                v=COMPARE[code](a,b)
        vals.append(v)
    assert type(v)==bool
    return v,diff,relation

def constraints(spec,want):
    v,c,op=evaluate(spec,0,0)
    a=evaluate(spec,1,0)[1]-c
    b=evaluate(spec,0,1)[1]-c
    assert evaluate(spec,MAX,MAX)[1]==a*MAX+b*MAX+c
    if (spec[0][-1].startswith('not:'))==want:
        op=NEG[op]
    le,lt=(a,b,-c),(a,b,-c-1)
    ge,gt=(-a,-b,c),(-a,-b,c-1)
    return {'<':[[lt]],'<=':[[le]],'>':[[gt]],'>=':[[ge]],
            '==':[[le,ge]],'!=':[[lt],[gt]]}[op]

def counterexample(old,new,maximum):
    for premise in constraints(new,True):
        for conclusion in constraints(old,False):
            point=feasible(premise+conclusion,maximum)
            if point is not None:
                assert evaluate(new,*point)[0] and not evaluate(old,*point)[0]
                return point
    return None

def pair(rng,i,maximum):
    mode=i%len(MODES)
    x,y=MODES[mode][1:3]
    half=(maximum+1)//2
    constants=[0,1,2,3,half-1,half,half+1,maximum-2,maximum-1,maximum,rng.randrange(maximum+1)]
    k,d=rng.choices(constants,k=2)
    n=max(0,min(maximum,k+rng.choice([-2,-1,0,1,2])))
    def term():
        def leaf():
            return rng.choice([x,y,rng.choice(constants)])
        return leaf() if rng.randrange(4)==0 else (leaf(),rng.choice('+-'),leaf())
    def emit(left,right,code=None):
        nodes=[]
        def encode(node):
            if type(node)==tuple:
                a=encode(node[0])
                b=encode(node[2])
                nodes.append(f'binary:{node[1]}:{a}:{b}')
            else:
                nodes.append(node if type(node)==str else f'usize:{node}')
            return len(nodes)-1
        a,b=encode(left),encode(right)
        if rng.randrange(2):
            a,b=b,a
        op=code or rng.choice(list(COMPARE))
        nodes.append(f'binary:{op}:{a}:{b}')
        if rng.randrange(2):
            nodes.append(f'not:{len(nodes)-1}')
        return tuple(nodes),mode
    shape=(i//len(MODES))%16
    if shape==0:
        p=emit((x,'+',y),k)
        return p,p
    if shape==1:
        return emit((x,'+',y),k),emit(n,(y,'+',x))
    if shape==2:
        return emit((x,'-',y),k),emit(x,(y,'+',n))
    if shape==3:
        return emit((x,'+',x),(y,'+',k)),emit((x,'+',x),(y,'+',n))
    if shape==4:
        return emit((x,'+',k),(y,'+',d)),emit((y,'+',d),(n,'+',x))
    if shape==5:
        return emit((x,'-',y),(y,'-',x)),emit(x,y)
    if shape==6:
        return emit((x,'+',y),(k,'-',d)),emit((y,'+',x),(n,'-',d))
    if shape==7:
        return emit((x,'-',y),(x,'-',k)),emit(y,n)
    if shape==8:
        return emit((x,'+',1),y),emit(x,y)
    if shape==9:
        return emit((x,'+',y),(maximum,'+',k)),emit((y,'+',x),(maximum,'+',n))
    if shape==10:
        return emit((x,'-',k),(y,'-',d)),emit((d,'+',x),(n,'+',y))
    return emit(term(),term()),emit(term(),term())

def export(cases,side):
    byte_view=['"Octets" slice shared 5','"View" ref shared 7','"Container" vec 5']
    lines=['valvalia-ir 1','source "arithmetic.vva"']+['type '+t for t in PRIMITIVES+byte_view]
    for key in sorted(cases,reverse=bool(side)):
        nodes,m=cases[key][side]
        clause=f'{MODES[m][0]} @0/{side+1}:1 '+' '.join(nodes)
        if m in (0,1):
            a,b=(4,4) if m==0 else (8,9)
            block=['2 4',clause,f'local "x" {a} let',f'local "y" {b} let','local "$" 4 let',
                   '@3:1 int 2 1','@3:2 drop 1','@3:3 drop 0','@3:4 return 2']
        else:
            ty={2:4,3:9,4:8}[m]
            block=[f'1 {ty}'+(' from 0' if m==4 else ''),clause,
                   f'local "x" {ty} let',f'local "$" {ty} let']
            block.append({2:'@3:1 read 1 copy 0',3:'@3:1 read 1 move 0',4:'@3:1 borrow 1 shared 0 deref'}[m])
            if m!=3:
                block.append('@3:2 drop 0')
            block.append('@3:3 return 1')
        lines.extend([f'fn "{key}" '+block[0],*block[1:],'endfn'])
    lines.extend(['fn "main" 0 0','local "$" 0 let','@3:1 unit 0','@3:2 return 0','endfn'])
    return ('\n'.join(lines)+'\n').encode()

def test_solver():
    rng=random.Random(0xC1ECE)
    maximum=7
    population=list(itertools.product(range(maximum+1),repeat=2))
    for i in range(4096):
        old,new=pair(rng,i,maximum)
        invalid=any([evaluate(new,*p)[0] and not evaluate(old,*p)[0] for p in population])
        assert (counterexample(old,new,maximum) is not None)==invalid,(old,new)
    print('Oracle self-test 4096 pairs against all 64 possible three-bit assignments each',flush=True)

# The untrusted fixture writer only considers cancellations of up to
# three rows in two dimensions. Supply a failing attempt even on misses.
def attempt(rows):
    def det(x, y):
        return x[0]*y[1] - x[1]*y[0]

    best = None
    for size in (1, 2, 3):
        for chosen in itertools.combinations(rows, size):
            if size == 1:
                weights = [1]
            elif size == 2:
                a, b = chosen
                weights = [abs(b[0] or b[1]), abs(a[0] or a[1])]
            else:
                a, b, c = chosen
                weights = [det(b,c), det(c,a), det(a,b)]
                if weights[0] < 0:
                    weights = [-w for w in weights]
            if min(weights) <= 0:
                continue
            x, y, limit = (sum(w*r[k] for w,r in zip(weights,chosen)) for k in range(3))
            if x or y:
                continue
            proof = f'sum {size}' + ''.join(f' {r[3]} {w}' for r,w in zip(chosen,weights))
            if limit < 0:
                return proof, True
            if best is None or limit < best[0]:
                best = limit, proof
    return best[1], False


def tree(old, new):
    # The two observable slots always occupy positions 0 and 1.
    rows = [(-1,0,0,0), (1,0,MAX,1), (0,-1,0,2), (0,1,MAX,3)]
    index = 6 if old[1] < 2 else 4
    splits = []
    for number, spec in enumerate((new,old)):
        cases = constraints(spec, number == 0)
        if len(cases) == 1:
            for row in cases[0]:
                rows.append((*row,index))
                index += 1
        else:
            node = len(spec[0])-1-int(spec[0][-1].startswith('not:'))
            splits.append((number,node,cases))

    def build(depth, facts):
        if depth == len(splits):
            return attempt(facts)
        number,node,cases = splits[depth]
        (left,a),(right,b) = [build(depth+1, facts+[(*case[0],index+depth)]) for case in cases]
        return f'split {number} {node} {left} {right}', a and b
    return build(0, rows)


# A small projection for the interpreter. The native pass compares every
# decoded node to the corresponding independently admitted IR graph.
def pack(spec):
    nodes, mode = spec
    x,y = MODES[mode][1:3]
    def token(node):
        if node == x:
            return 'x'
        if node == y:
            return 'y'
        if node.startswith('usize:'):
            return node[6:]
        if node.startswith('not:'):
            return '!'
        _,op,a,b = node.split(':')
        assert int(a) < 10 and int(b) < 10
        return a+b+op
    return ','.join(map(token,nodes))


def corpus():
    rng = random.Random(0xC12264)
    cases = {f'g{i:05}':pair(rng,i,MAX) for i in range(5120)}
    digest = hashlib.sha256()
    for start in range(0,5120,256):
        batch = {key:cases[key] for key in list(cases)[start:start+256]}
        for side in (0,1):
            digest.update(export(batch,side))
    assert digest.hexdigest() == '1a77cde321c05f8998d4bff5af973bbf7f5c0d83cdcfca5a48ae62e3bee4e310'
    valid = accepted = 0
    proofs = []
    for key,(old,new) in cases.items():
        ok = counterexample(old,new,MAX) is None
        proof, closes = tree(old,new)
        assert not closes or ok, key
        valid += ok
        accepted += closes
        proofs.append(f'{key} {int(ok)} {int(closes)} {pack(old)} {pack(new)} {proof}\n')
    assert valid == 2002 and accepted > 0
    print('pairs',len(cases),'valid',valid,'certified',accepted)
    return export(cases,0) + b'---\n' + export(cases,1) + b'---\n' + ''.join(proofs).encode()


if __name__ == '__main__':
    test_solver()
    data = corpus()
    path = Path(__file__).with_name('pairs.gz')
    if sys.argv[1:] == ['--write']:
        path.write_bytes(gzip.compress(data,mtime=0))
    assert gzip.decompress(path.read_bytes()) == data
    print('PASS proof oracle expected=5120 completed=5120 results=5120 complete')
