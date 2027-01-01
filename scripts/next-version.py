#!/usr/bin/env python3
"""Compute the next stable Lodestar version from Conventional Commits."""

import pathlib
import re
import subprocess
import sys


def git(*args, check=True):
    return subprocess.run(["git", *args], text=True, capture_output=True, check=check)


def version_tuple(value):
    match = re.fullmatch(r"v?([0-9]+)\.([0-9]+)\.([0-9]+)", value.strip())
    return tuple(map(int, match.groups())) if match else None


def main():
    root = pathlib.Path(git("rev-parse", "--show-toplevel").stdout.strip())
    # An atomic manual prerelease push also triggers the main workflow.
    # Only suppress that exact commit. Its changes still count on later pushes.
    at_head = git("tag", "--points-at", "HEAD").stdout.splitlines()
    if any(re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+-[0-9A-Za-z.-]+", tag) for tag in at_head):
        return
    tags = [(version_tuple(tag), tag) for tag in git("tag", "--list", "v*").stdout.splitlines()
            if version_tuple(tag)]
    if tags:
        previous, tag = max(tags)
        # A newer main push may have released before this run started.
        if git("merge-base", "--is-ancestor", "HEAD", tag, check=False).returncode == 0:
            return
        if git("merge-base", "--is-ancestor", tag, "HEAD", check=False).returncode != 0:
            raise SystemExit(f"Latest stable tag {tag} is not on this history")
        revision = f"{tag}..HEAD"
    else:
        previous = version_tuple((root / "VERSION").read_text())
        if previous is None:
            raise SystemExit("VERSION must contain a stable X.Y.Z version")
        revision = "HEAD"

    header = re.compile(
        r"^[*-]?\s*(feat|fix|perf|docs|chore|ci|test|tests|style|refactor|build|revert)"
        r"(?:\([^)]*\))?(!)?:\s+\S", re.IGNORECASE
    )
    breaking = re.compile(r"^BREAKING[ -]CHANGE:\s*", re.IGNORECASE)
    messages = git("log", "--format=%B%x00", revision).stdout.split("\0")
    bump = 0
    for message in messages:
        for line in message.splitlines():
            if breaking.match(line):
                bump = 3
            match = header.match(line)
            if not match:
                continue
            kind, bang = match.groups()
            if bang:
                bump = 3
            elif kind.lower() == "feat":
                bump = max(bump, 2)
            elif kind.lower() in ("fix", "perf"):
                bump = max(bump, 1)

    major, minor, patch = previous
    if bump == 3:
        result = (major + 1, 0, 0) if major else (0, minor + 1, 0)
    elif bump == 2:
        result = (major, minor + 1, 0)
    elif bump == 1:
        result = (major, minor, patch + 1)
    else:
        return
    print(".".join(map(str, result)))


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.stderr.strip()) from error
