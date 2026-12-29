"""Guard against retaining a partial proposal on loss of one coupon."""
import difflib
import shutil


BAD_RETRY = """let mut partial = crate::search::none();
                for pick in proposal.price.plan.picks {
                    if self.ledger.counts[pick.id].free != 0 {
                        partial.saved += pick.amount;
                        partial.picks.push(pick);
                    }
                }
                let price = crate::quote::price(&self.baskets[index], &self.cat, partial);
                self.batch.post(crate::batch::Proposal { id: retry, price }, out);"""


def wrong_transcript(correct):
    # These are the only permitted differences in the reduced two-apple case.
    assert correct.count("total 75\n") == 2 and correct.count("total 60\n") == 2
    assert "sale 2 lane 1\nuse B 1 25\nprice 100 25 75\n" in correct
    assert "sale 1 lane 2\nuse A 1 40\nprice 100 40 60\n" in correct
    return (correct.replace("proposal 1 1 1 2 25 75", "proposal 1 1 1 2 0 100")
            .replace("use B 1 25\n", "")
            .replace("price 100 25 75", "price 100 0 100")
            .replace("line 1 apple 100 B 25 75", "line 1 apple 100 - 0 100")
            .replace("total 75\n", "total 100\n")
            .replace("stock B 1 0 1 0", "stock B 1 1 0 0")
            .replace("stock B 1 0 0 1", "stock B 1 1 0 0")
            .replace("closed 2 0 2 200 65 135", "closed 2 0 2 200 40 160"))


def scratch(here, temp):
    mutant = temp / "wrong"
    mutant.mkdir()
    for source in here.glob("*.vva"):
        shutil.copyfile(source, mutant / source.name)
    path = mutant / "shop.vva"
    source = path.read_text()
    target = "self.dispatch(&[retry], out);"
    assert source.count(target) == 1
    path.write_text(source.replace(target, BAD_RETRY))
    return mutant / "main.vva"


def distinguish(compare, engine, want, got):
    try:
        compare("wrong retry", want, got)
    except SystemExit:
        compare("wrong retry, expected signature", wrong_transcript(want), got)
        print(f"PASS {engine} rejected wrong retry, lane 2 pays 60 in both, "
              "lane 1 pays 100 instead of 75 and B stays free", flush=True)
        print("".join(difflib.unified_diff(want.splitlines(True), got.splitlines(True),
                                           "correct", "wrong", n=0)), flush=True)
        return
    raise SystemExit("wrong retry passed the oracle")
