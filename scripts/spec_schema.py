"""Write bimforge/author/spec.schema.json, the spec's published schema
(W.14), from the family schema files and the registry.

    python scripts/spec_schema.py           # write it
    python scripts/spec_schema.py --check   # fail if it would change

The file is written with sorted keys and LF endings, so it is the same
bytes on every platform; --check reads it back in text mode (a CRLF
checkout reads as LF) and compares the text.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bimforge.author.spec_schema import spec_schema  # noqa: E402

OUT = ROOT / "bimforge" / "author" / "spec.schema.json"


def render() -> str:
    return json.dumps(spec_schema(), indent=2, sort_keys=True) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="fail (exit 1) if the file would change")
    args = ap.parse_args(argv)
    text = render()
    rel = OUT.relative_to(ROOT).as_posix()
    if args.check:
        if not OUT.is_file() or OUT.read_text("utf-8") != text:
            print(f"{rel} is stale: run python scripts/spec_schema.py",
                  file=sys.stderr)
            return 1
        print(f"{rel} current")
        return 0
    OUT.write_text(text, "utf-8", newline="\n")
    print(f"wrote {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
