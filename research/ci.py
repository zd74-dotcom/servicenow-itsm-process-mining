"""Read-only GitHub check for a research PR at an explicitly reviewed base and head."""
import argparse
import json
import re
import subprocess

from .archive import encode

REPOSITORY = "zd74-dotcom/servicenow-itsm-process-mining"
WORKFLOW = ".github/workflows/ci.yml"
REQUIRED_STEPS = {
    "Rebuild from source", "Validate calculations and artifacts",
    "Exercise offline charts and controls at four screen widths",
}


def public_get(path):
    # Only read public metadata. No credential, redirect, user-supplied host or mutation.
    url = f"https://api.github.com/repos/{REPOSITORY}/{path}"
    return json.loads(subprocess.check_output([
        "curl", "-q", "--fail", "--silent", "--show-error", "--proto", "=https",
        "--max-time", "30", "--max-filesize", "4000000", "--retry", "2", url,
    ]))


def passed(obj):
    return obj["status"] == "completed" and obj["conclusion"] == "success"


def verify(number, base, head, get=public_get):
    if (type(number) is not int or number <= 0 or base == head
            or any(not re.fullmatch("[0-9a-f]{40}", sha) for sha in (base, head))):
        raise ValueError("Supply the PR number and two distinct full commit SHAs")
    runs = get(f"actions/workflows/ci.yml/runs?event=pull_request&head_sha={head}&per_page=100")
    if runs["total_count"] != 1 or len(runs["workflow_runs"]) != 1:
        raise ValueError("Missing or ambiguous pull request CI for this head")
    run = runs["workflow_runs"][0]
    if (run["event"] != "pull_request" or run["path"] != WORKFLOW
            or run["head_sha"] != head or run["repository"]["full_name"] != REPOSITORY
            or run["head_repository"]["full_name"] != REPOSITORY or not passed(run)
            or type(run["id"]) is not int or type(run["run_attempt"]) is not int):
        raise ValueError("Expected a successful same-repository CI run on the reviewed head")
    linked = run["pull_requests"]
    if (len(linked) != 1 or linked[0]["number"] != number
            or linked[0]["head"]["sha"] != head or linked[0]["base"]["sha"] != base):
        raise ValueError("CI is not linked to this PR and its reviewed commits")

    jobs = get(f"actions/runs/{run['id']}/jobs?filter=latest&per_page=100")
    if jobs["total_count"] != 1 or len(jobs["jobs"]) != 1:
        raise ValueError("Review the changed CI job list")
    job = jobs["jobs"][0]
    if (job["name"] != "verify" or job["run_id"] != run["id"]
            or job["head_sha"] != head or job["run_attempt"] != run["run_attempt"]
            or not passed(job) or not all(passed(s) for s in job["steps"])
            or not REQUIRED_STEPS.issubset({s["name"] for s in job["steps"]})):
        raise ValueError("Missing, skipped or unsuccessful CI work")

    pr = get(f"pulls/{number}")
    if (pr["number"] != number or pr["state"] != "open" or pr["merged"] is not False
            or pr["draft"] is not False or pr["mergeable"] is not True
            or pr["mergeable_state"] != "clean" or pr["base"]["ref"] != "main"
            or pr["base"]["sha"] != base or pr["head"]["sha"] != head
            or pr["head"]["ref"] != run["head_branch"]
            or not pr["head"]["ref"].startswith("research/")
            or any(pr[side]["repo"]["full_name"] != REPOSITORY for side in ("base", "head"))
            or get("branches/main")["commit"]["sha"] != base):
        raise ValueError("The PR is not clean or the reviewed branch tips have moved")
    return {
        "repository": REPOSITORY, "pr": number, "base_sha": base, "head_sha": head,
        "outcome": "ci_verified", "run_id": run["id"], "attempt": run["run_attempt"],
        "run_url": f"https://github.com/{REPOSITORY}/actions/runs/{run['id']}",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int)
    parser.add_argument("base")
    parser.add_argument("head")
    args = parser.parse_args()
    print(encode(verify(args.pr, args.base, args.head)), end="")
