"""Paired calls, full-result comparisons and process-local native sampling."""
import re
import subprocess
import time
from pathlib import Path


def scenario(lib,frames,k,cut,rev,test="ok",t=0):
    suffix = f" {cut} {rev} {test} {t}"
    q = lib.request("scoped",frames,k)
    revision = int(test == "old")
    attempts = len(frames)+revision+int(test!="ok")
    if revision:
        suffix += " 0 0 0 2 2 22 22"
        frames = lib.changed(frames,(0,0,0,["22","22"]),2,2)
    out = f"jobs {attempts} {revision}"
    if test!="ok":
        why = "revision" if revision else test
        out += f" reject {why} {int(test=='duplicate')} request {t+1+revision}"
    out += " "+lib.batch(frames,k)
    total = lib.cost(lib.schedule(frames,k)[1])
    out += f" pixels {total} "+" ".join(lib.screens(frames,2,2))
    return q+suffix,out


def scenarios(lib):
    for cut in (0,1,2):
        for rev in (0,1):
            yield scenario(lib,lib.GROUPS,3,cut,rev)
    # Reflections coincide across the cut at side eight as well.
    corner = "3" + "0" * 63
    first = [corner, corner[::-1], corner[::-1], corner]
    large = [first, first, [corner, "0" * 64, corner, corner[::-1]]]
    q = lib.request("scoped", large, 2, 2, 8)
    loads = lib.cost(lib.schedule(large, 2, 8)[1])
    pixels = " ".join(lib.screens(large, 2, 8))
    yield q + " 1 1 ok 0", f"jobs 3 0 {lib.batch(large, 2, 2, 8)} pixels {loads} {pixels}"
    yield scenario(lib,lib.solid(*(["00"]*24+["11"])),1,1,1)
    for i,name in enumerate(("missing","request","partition","document","frame","duplicate",
                             "state","position","content","retained","old")):
        last = "01" if name=="retained" else "22"
        yield scenario(lib,lib.solid("01",last),2,1,i%2,name,0 if name=="old" else 1)
    yield lib.request("scoped",lib.solid("01"),1)+" 1 0 ok 0","err capacity 0 2 1"
    yield lib.request("scoped",lib.solid("01"))+" 2 1 ok 0","err range 8"


def records(lib):
    for q,expected in scenarios(lib):
        yield q,expected
        yield q.replace("scoped","serial",1),expected


def sample(lib,ir,tmp,width):
    cmd = [lib.COMPILER,"build",ir,*lib.FLAGS,*lib.GRANTS,"--grant",f"threads={width}"]
    binary = tmp/f"sample-{width}"
    lib.run(cmd+["-o",binary])
    q,a = scenario(lib,lib.GROUPS*4,3,1,1)
    repeats = 100
    source = tmp/"repeat.in"
    source.write_text((q+"\n")*repeats)
    dest = tmp/"repeat.out"
    histogram = {}
    with source.open("rb") as inp, dest.open("wb") as out:
        child = subprocess.Popen([binary],stdin=inp,stdout=out)
        try:
            tasks = Path(f"/proc/{child.pid}/task")
            deadline = time.monotonic()+30
            while child.poll() is None:
                if time.monotonic()>deadline:
                    raise TimeoutError(binary)
                try:
                    count = len(list(tasks.iterdir()))
                    histogram[count]=histogram.get(count,0)+1
                except FileNotFoundError:
                    break
                time.sleep(0.0002)
            assert child.wait(timeout=10)==0
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    assert dest.read_text()==(a+"\n")*repeats and histogram
    print(f"native grant={width} row_slots=2 samples={histogram} peak={max(histogram)} "
          f"expected={repeats} completed={repeats} missing=0")


def emit(lib,tmp):
    ir = tmp/"tile.vvair"
    lib.run([lib.COMPILER,"ir",lib.HERE/"main.vva",*lib.FLAGS,"-o",ir])
    body = ir.read_text()
    assert body.startswith("valvalia-ir 1\n")
    spawn = body.split('fn "$std::task::spawn<',1)[1].split("endfn",1)[0]
    sites = re.findall(r"^@\S+ par\n@\S+ call .*\n@\S+ call .*",spawn,re.M)
    assert sites
    print("spawn paired sites",len(sites),sites[0].replace("\n"," / "))
    return ir


def check(lib,engine,rust,tmp,ir):
    suite = list(records(lib))
    lib.compare("Rust serial/scoped",[rust],suite,tmp)
    for width in (1,2,4):
        cmd = [lib.COMPILER,"run",ir,*lib.FLAGS,"--engine",engine,
               *lib.GRANTS,"--grant",f"threads={width}"]
        lib.compare(f"{engine} grant={width} row_slots=2",cmd,suite,tmp)
        if engine=="native":
            sample(lib,ir,tmp,width)
