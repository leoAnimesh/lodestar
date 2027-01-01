#!/usr/bin/env python3
"""Compare stable versions for release publication and Homebrew updates."""

import pathlib
import re
import sys


def stable_version(value):
    match = re.fullmatch(r"v?([0-9]+)\.([0-9]+)\.([0-9]+)", value.strip())
    return tuple(map(int, match.groups())) if match else None


def main():
    if len(sys.argv) != 3 and len(sys.argv) != 4:
        raise SystemExit("usage: release_order.py publish VERSION | cask VERSION CASK")
    mode, version = sys.argv[1:3]
    candidate = stable_version(version)
    if candidate is None:
        raise SystemExit("expected a stable X.Y.Z version")
    if mode == "publish" and len(sys.argv) == 3:
        published = [stable_version(line) for line in sys.stdin]
        allowed = all(candidate >= other for other in published if other is not None)
    elif mode == "cask" and len(sys.argv) == 4:
        cask = pathlib.Path(sys.argv[3]).read_text()
        matches = re.findall(r'^  version "([^"]+)"$', cask, re.MULTILINE)
        current = stable_version(matches[0]) if len(matches) == 1 else None
        if current is None:
            raise SystemExit("expected one stable version in the cask")
        allowed = candidate >= current
    else:
        raise SystemExit("usage: release_order.py publish VERSION | cask VERSION CASK")
    print("true" if allowed else "false")


if __name__ == "__main__":
    main()
