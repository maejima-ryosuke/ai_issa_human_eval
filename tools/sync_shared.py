"""Prepare a public sync from an explicitly released, reviewed research snapshot."""

import base64
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "repos/HarmoLab/haiku_loop"
RELEASE = "experiments/longitudinal/public-release.json"
LOCK = "shared.lock.json"


def api(path):
    # Do not echo private API responses into public Actions logs.
    result = subprocess.run(["gh", "api", f"{SOURCE}/{path}"], capture_output=True)
    if result.returncode:
        raise RuntimeError("Cannot read release metadata or content. Check research access.")
    return json.loads(result.stdout)


def fetch(path, ref):
    item = api(f"contents/{path}?ref={ref}")
    if item["type"] != "file" or item.get("target") or item["encoding"] != "base64":
        raise ValueError("Expected regular file")
    return base64.b64decode(item["content"]).replace(b"\r\n", b"\n")


def digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def approved(pr, reviews):
    if not (
        pr["merged_at"]
        and pr["base"]["ref"] == "main"
        and pr["head"]["repo"]
        and pr["head"]["repo"]["full_name"] == "HarmoLab/haiku_loop"
        and any(x["name"] == "publish-human-app" for x in pr["labels"])
    ):
        return False
    latest = {}
    for review in reviews:
        if review["author_association"] not in {"MEMBER", "OWNER", "COLLABORATOR"}:
            continue
        if not review["user"] or review["user"]["id"] == pr["user"]["id"]:
            continue
        if review["state"] in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            latest[review["user"]["id"]] = review
    return any(
        r["state"] == "APPROVED"
        and r["commit_id"] == pr["head"]["sha"]
        and r["submitted_at"] <= pr["merged_at"]
        for r in latest.values()
    ) and not any(r["state"] == "CHANGES_REQUESTED" for r in latest.values())


def prepare(root, manifest, ref):
    lock = json.loads((root / LOCK).read_text(encoding="utf8"))
    if manifest["destination"] != "maejima-ryosuke/ai_issa_human_eval" or not manifest["publish"]:
        return False
    target = manifest["files"]
    if set(target) != set(lock):
        raise ValueError("Shared paths changed. Review the allowlist separately.")
    updates = {}
    for path, old in lock.items():
        dest = root / path
        if (
            not dest.resolve().is_relative_to(root.resolve())
            or dest.is_symlink()
            or digest(dest.read_bytes()) != old
        ):
            raise ValueError("App copy drifted from its lock")
        if target[path] == old:
            continue
        data = fetch(path, ref)
        if digest(data) != target[path] or len(data) > 200000:
            raise ValueError("Content does not match approved release")
        if re.search(rb"sk-[A-Za-z0-9_-]{16,}|gh[pousr]_|github_pat_|BEGIN .*PRIVATE KEY", data):
            raise ValueError("Possible credential")
        if path.endswith(".py"):
            try:
                compile(data, path, "exec")
            except SyntaxError:
                raise ValueError("Invalid Python") from None
        updates[dest] = data
    if not updates:
        return False
    for dest, data in updates.items():
        dest.write_bytes(data)
    (root / LOCK).write_text(json.dumps(target, sort_keys=True, indent=2) + "\n", encoding="utf8")
    return True


def main():
    commits = api(f"commits?sha=main&path={RELEASE}&per_page=1")
    if not commits:
        return
    sha = commits[0]["sha"]
    prs = api(f"commits/{sha}/pulls")
    for link in prs:
        pr = api(f"pulls/{link['number']}")
        if not pr["merged_at"]:
            continue
        reviews = api(f"pulls/{pr['number']}/reviews?per_page=100")
        if len(reviews) >= 100 or not approved(pr, reviews):
            continue
        head = pr["head"]["sha"]
        released = fetch(RELEASE, "main")
        if released != fetch(RELEASE, head) or released != fetch(RELEASE, pr["merge_commit_sha"]):
            raise ValueError("Manifest changed during merge")
        if prepare(ROOT, json.loads(released), head):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out:
                print("branch=sync/shared-" + digest(released)[:20], file=out)
        return


if __name__ == "__main__":
    main()
