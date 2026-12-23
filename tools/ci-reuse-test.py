#!/usr/bin/env python3
"""Exercise main's branch evidence policy without contacting GitHub."""

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest


sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("reuse", Path(__file__).with_name("ci-reuse.py"))
reuse = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reuse)
repo = "example/valvalia"
sha = "a" * 40
ok = dict(status="completed", conclusion="success")


def run(name, number):
    return dict(**ok, id=number, run_attempt=2, name=name, event="push", head_sha=sha,
                head_branch="work/stack", path=f".github/workflows/{name}.yml",
                repository=dict(full_name=repo), head_repository=dict(full_name=repo))


def jobs(number, steps):
    return dict(total_count=len(steps), jobs=[
        dict(**ok, name=name, run_id=number, run_attempt=2, head_sha=sha,
             steps=[dict(**ok, name=step) for step in names]) for name, names in steps.items()])


def matrix(script):
    return json.loads(subprocess.check_output(["bash", script, "--matrix"]))["shard"]


runs = dict(total_count=2, workflow_runs=[run("check", 1), run("witness", 2)])
check = jobs(1, {
    "gate-plan": ["Test branch qualification"],
    "bootstrap": ["Build two generations from the seed"],
    "fixed-point": ["Prove the fixed point of the shared compiler"],
    "gate": ["Require the partition, the fixed point and every native shard"],
    "real-program-host-tools": ["Checked Git projection and production probe", "Beyond-Rust census verdicts"],
    **{f"gate-shard ({shard})": ["Native gate"] for shard in matrix("tools/check.sh")},
})
witness = jobs(2, {
    "prepare": ["Test branch qualification", "Bootstrap once for the Rust comparisons"],
    **{f"witness ({shard})": ["Verify and run this partition"] for shard in matrix("witness/check.sh")},
})


class Qualification(unittest.TestCase):
    def verify(self, listing=runs, native=check, rust=witness):
        responses = {
            f"runs?event=push&head_sha={sha}&per_page=100": listing,
            "runs/1/attempts/2/jobs?per_page=100": native,
            "runs/2/attempts/2/jobs?per_page=100": rust,
        }
        reuse.api = responses.__getitem__
        return reuse.evidence(repo, sha)

    def test_complete(self):
        self.assertEqual(self.verify(), "check 1/attempts/2 witness 2/attempts/2")

    def test_origin(self):
        for change in (dict(head_sha="b" * 40), dict(event="pull_request"), dict(event="workflow_dispatch"),
                       dict(head_branch="main"), dict(head_branch="work/other"), dict(path="other.yml"),
                       dict(head_repository=dict(full_name="other/repo")), dict(status="in_progress"),
                       dict(conclusion="cancelled"), dict(run_attempt=0)):
            listing = deepcopy(runs)
            listing["workflow_runs"][0].update(change)
            self.assertIsNone(self.verify(listing), change)

    def test_attempt(self):
        for change in (dict(head_sha="b" * 40), dict(run_attempt=1), dict(run_id=3),
                       dict(conclusion="skipped"), dict(conclusion="failure")):
            data = deepcopy(check)
            data["jobs"][2].update(change)
            self.assertIsNone(self.verify(native=data), change)

    def test_partition(self):
        for index in range(len(check["jobs"])):
            data = deepcopy(check)
            del data["jobs"][index]
            data["total_count"] -= 1
            self.assertIsNone(self.verify(native=data))
        data = deepcopy(check)
        data["jobs"][-1]["name"] = "gate-shard (focus-world)"
        self.assertIsNone(self.verify(native=data))
        data["jobs"][-1] = data["jobs"][0]
        self.assertIsNone(self.verify(native=data))
        self.assertIsNone(self.verify(native=dict(check, total_count=101)))

    def test_bootstrap(self):
        for name in ("bootstrap", "fixed-point"):
            for change in (dict(conclusion="failure"), dict(conclusion="skipped"), dict(steps=[]), dict(run_id=2)):
                data = deepcopy(check)
                next(job for job in data["jobs"] if job["name"] == name).update(change)
                self.assertIsNone(self.verify(native=data), (name, change))

    def test_witness_job_and_step(self):
        for index in range(len(witness["jobs"])):
            data = deepcopy(witness)
            data["jobs"][index]["conclusion"] = "failure"
            self.assertIsNone(self.verify(rust=data))
            data["jobs"][index]["conclusion"] = "success"
            data["jobs"][index]["steps"][0]["conclusion"] = "skipped" if index == 0 else "failure"
            self.assertIsNone(self.verify(rust=data))


if __name__ == "__main__":
    unittest.main()
