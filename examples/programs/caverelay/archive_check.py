from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import warnings
from zipfile import ZipFile, ZipInfo, ZIP_STORED

from season_check import SOURCE, compare, decode, levels, trace

MISSIONS = {6: ("M 5 1 4 0 2 4 0 00210 10000", "5226", "0000"),
            10: ("M 6 1 5 3 3 5 0 200010 000100", "54446", "00000"),
            35: ("M 7 1 6 4 5 6 0 2444010 0000100", "544446", "000000")}


def pack_for(seeds):
    return "relay1\n" + "".join(f"{s+1} Seed{s} 0 1 - {MISSIONS[s][0]}\n" for s in seeds)


def archive(seeds, broken=False):
    buf = BytesIO()
    with ZipFile(buf, "w") as files, warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Duplicate name")
        for i, seed in enumerate(seeds):
            mission, a, b = MISSIONS[seed]
            if broken and i == len(seeds)-1:
                a = "0" * len(a)
            entry = ZipInfo(f"s{seed}.txt")
            entry.create_system = 3
            entry.external_attr = 0o600 << 16
            files.writestr(entry, f"seed {seed}\n{mission}\nR {a} {b}\n")
    return buf.getvalue()


def exchange(target, run):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        path, stored = root / "relay.zip", root / "challenges"
        seeds = list(MISSIONS)
        compare(run(root, ["bundle 6 10 35", "bundle 0", "bundle 6 6"]),
                ["bundle 3", "E zip 2 witness", "E zip 0 duplicate"])
        assert path.read_bytes() == archive(seeds)
        with ZipFile(path) as z:
            assert z.testzip() is None and z.namelist() == [f"s{s}.txt" for s in seeds]
            for entry, seed in zip(z.infolist(), seeds):
                m, a, b = MISSIONS[seed]
                assert entry.compress_type == ZIP_STORED
                assert z.read(entry) == f"seed {seed}\n{m}\nR {a} {b}\n".encode()
        seeds.reverse()
        valid = archive(seeds)
        path.write_bytes(valid)
        commands = [f"play {s+1} {MISSIONS[s][1]} {MISSIONS[s][2]}" for s in seeds]
        compare(run(root, ["admit"]), ["admit 3", *commands])
        pack = pack_for(seeds)
        assert stored.read_text() == pack
        (root / "pack").write_text(pack)
        rows = []
        for s in seeds:
            rows += trace(levels(pack)[s+1][2], decode(*MISSIONS[s][1:]))[1]
        compare(run(root, commands), rows)
        for value, why in [(archive([6, 6]), "0 duplicate"), (valid[:-1], "0 format"),
                           (valid.replace(b"R 544446", b"R 044446"), "0 checksum"),
                           (archive([6, 10], True), "2 witness")]:
            path.write_bytes(value)
            compare(run(root, ["admit"]), ["E zip " + why])
            assert stored.read_text() == pack
    print("3 stored members each direction, 3 imported replays, 4 atomic import refusals")
