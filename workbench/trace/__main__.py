"""Check trace files for tampering (slice 4b).

    python -m workbench.trace verify traces/scenario/20261220T170311_123456Z
    python -m workbench.trace verify traces/scenario/<run>/HOST/<file>.jsonl

Each argument is a ``.jsonl`` file or a directory (searched recursively).
Prints OK or the first seq at which the hash chain breaks and why (edited,
removed, reordered). Exit status 0 when every file verifies, 1 otherwise.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from workbench.trace.chain import verify_file


def cmd_verify(args: argparse.Namespace) -> int:
    files: list[Path] = []
    for arg in args.paths:
        path = Path(arg)
        if path.is_dir():
            files += sorted(path.rglob("*.jsonl"))
        elif path.is_file():
            files.append(path)
        else:
            print(f"MISSING  {path}", file=sys.stderr)
            return 2
    if not files:
        print("No .jsonl files found.", file=sys.stderr)
        return 2
    failed = 0
    for path in files:
        verdict = verify_file(path)
        failed += not verdict.ok
        print(f"{'OK    ' if verdict.ok else 'FAILED'}  {path}  {verdict.describe()}")
    print(f"{len(files) - failed} of {len(files)} file(s) verified.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m workbench.trace", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify", help="Recompute the hash chain of trace files.")
    verify.add_argument("paths", nargs="+", help="JSONL files or directories.")
    verify.set_defaults(func=cmd_verify)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
