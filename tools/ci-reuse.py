#!/usr/bin/env python3
"""Find complete branch push evidence for a fast-forward of main."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys


def api(path):
    return json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/{path}"], timeout=20))


def fast_forward(event, sha):
    before = event["before"]
    return (event["ref"] == "refs/heads/main" and event["after"] == sha and
            event["created"] is False and event["deleted"] is False and event["forced"] is False and
            re.fullmatch("[0-9a-f]{40}", before) and before != sha and
            subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == sha and
            subprocess.run(["git", "merge-base", "--is-ancestor", before, sha]).returncode == 0)


def passed(record):
    return record["status"] == "completed" and record["conclusion"] == "success"


def requirements(workflow):
    if workflow == "check":
        jobs = {
            "gate-plan": {"Test branch qualification"},
            "bootstrap": {"Build two generations from the seed"},
            "fixed-point": {"Prove the fixed point of the shared compiler"},
            "gate": {"Require the partition, the fixed point and every native shard"},
            "real-program-host-tools": {"Checked Git projection and production probe",
                                        "Beyond-Rust census verdicts"},
        }
        script, job, step = "tools/check.sh", "gate-shard", "Native gate"
    else:
        jobs = {"prepare": {"Test branch qualification", "Bootstrap once for the Rust comparisons"}}
        script, job, step = "witness/check.sh", "witness", "Verify and run this partition"
    matrix = json.loads(subprocess.check_output(["bash", script, "--matrix"], timeout=30))
    shards = matrix["shard"]
    if not shards or len(shards) != len(set(shards)):
        raise ValueError("invalid shard list")
    jobs.update({f"{job} ({shard})": {step} for shard in shards})
    return jobs


def complete(run):
    # Pin one attempt. A partial rerun cannot borrow jobs from an earlier one.
    if any(type(n) is not int or n < 1 for n in (run["id"], run["run_attempt"])):
        return False
    data = api(f"runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100")
    jobs = data["jobs"]
    required = requirements(run["name"])
    if data["total_count"] != len(jobs):
        return False
    for job in jobs:
        if (job["run_id"] != run["id"] or job["run_attempt"] != run["run_attempt"] or
                job["head_sha"] != run["head_sha"]):
            return False
        if (run["name"] == "check" and job["name"] == "change-certificate" and
                job["conclusion"] == "skipped"):
            continue
        steps = required.pop(job["name"], None)
        # A successful job may have skipped its required steps.
        if not steps or not passed(job) or not steps.issubset(s["name"] for s in job["steps"] if passed(s)):
            return False
    return not required


def evidence(repo, sha):
    data = api(f"runs?event=push&head_sha={sha}&per_page=100")
    if data["total_count"] != len(data["workflow_runs"]):
        return None
    runs = {}
    for run in data["workflow_runs"]:
        name = run["name"]
        if (name in ("check", "witness") and run["path"] == f".github/workflows/{name}.yml" and
                run["event"] == "push" and run["head_sha"] == sha and
                run["repository"]["full_name"] == run["head_repository"]["full_name"] == repo and
                run["head_branch"] and run["head_branch"] != "main"):
            if name not in runs or run["id"] > runs[name]["id"]:
                runs[name] = run
    if (len(runs) == 2 and runs["check"]["head_branch"] == runs["witness"]["head_branch"] and
            all(passed(run) and complete(run) for run in runs.values())):
        return " ".join(f"{name} {run['id']}/attempts/{run['run_attempt']}" for name, run in runs.items())
    return None


def main():
    env = os.environ
    if env["GITHUB_EVENT_NAME"] != "push" or env["GITHUB_REF"] != "refs/heads/main":
        return
    try:
        sha = env["GITHUB_SHA"]
        if fast_forward(json.loads(Path(env["GITHUB_EVENT_PATH"]).read_bytes()), sha):
            result = evidence(env["GITHUB_REPOSITORY"], sha)
            if result:
                with open(env["GITHUB_STEP_SUMMARY"], "a") as summary:
                    print(f"Reused full branch checks for {sha} from {result}", file=summary)
                print(f"evidence={result}")
                return
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"Branch evidence unavailable ({type(error).__name__})", file=sys.stderr)
    print("Running full checks on main", file=sys.stderr)


if __name__ == "__main__":
    main()
