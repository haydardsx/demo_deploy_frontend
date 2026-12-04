"""核对部署示例的版本 PR 和维护改动范围。"""

import json
import os
from pathlib import Path
import re
import subprocess


VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
DEVELOPMENT = r"(?:feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)/[a-z0-9]+(?:-[a-z0-9]+)*"
REPOSITORY_FILES = {".gitignore", ".gitattributes", ".editorconfig", ".github/CODEOWNERS"}


def release_version(branch):
    match = re.fullmatch("release/(" + VERSION + ")", branch)
    return match[1] if match else None


def maintenance(base, head):
    changes = subprocess.check_output([
        "git", "diff", "--no-renames", "--raw", "-z", base + "..." + head, "--",
    ]).split(b"\0")
    if len(changes) < 3 or changes.pop() != b"":
        return False
    fields = iter(changes)
    for header, filename in zip(fields, fields, strict=True):
        before, after, *_ = header.lstrip(b":").split()
        if not {before, after} <= {b"100644", b"100755", b"000000"}:
            return False
        path = filename.decode("utf-8")
        allowed = (
            path in REPOSITORY_FILES or path.startswith(("test/", "tests/")) or
            path.endswith(".md") and ("/" not in path or path.startswith("docs/")) or
            path.startswith(".github/") and path.endswith((".py", ".yml", ".yaml", ".sh"))
        )
        if not allowed:
            return False
    return True


def validate(pull, repository):
    source, target = pull["head"], pull["base"]
    if (source.get("repo") or {}).get("full_name") != repository or target["repo"]["full_name"] != repository:
        raise ValueError("Use a branch in this repository")
    if not all(re.fullmatch(r"[a-f0-9]{40}", ref["sha"]) for ref in (source, target)):
        raise ValueError("Invalid pull request revisions")
    version = release_version(source["ref"])
    if version and target["ref"] == "main":
        if json.loads(Path("package.json").read_text(encoding="utf-8"))["version"] != version:
            raise ValueError("Package and release branch versions must match")
        return
    if len(source["ref"]) > 64 or not re.fullmatch(DEVELOPMENT, source["ref"]):
        raise ValueError("Use a typed contribution branch")
    if release_version(target["ref"]):
        owner = repository.split("/")[0]
        pulls = subprocess.check_output([
            "gh", "api", "--paginate", "--slurp",
            f"repos/{repository}/pulls?state=closed&base=main&head={owner}:{target['ref']}",
        ])
        if any(pr.get("merged_at") and pr["head"]["ref"] == target["ref"] and
               (pr["head"].get("repo") or {}).get("full_name") == repository
               for page in json.loads(pulls) for pr in page):
            raise ValueError("The release branch has already merged")
        return
    if target["ref"] != "main" or not maintenance(target["sha"], source["sha"]):
        raise ValueError("Product changes require a versioned release branch")


if __name__ == "__main__":
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    validate(event["pull_request"], os.environ["GITHUB_REPOSITORY"])
