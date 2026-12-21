"""Generate (or check) the Python code of ``proto/embedding.proto`` in ``libs/contracts`` (decision D5).

    uv run poe proto         # regenerate
    uv run poe proto-check   # exit 1 if the committed code differs from what the .proto generates

The include path maps ``proto/`` to the package ``wse_contracts/embedding`` so the generated ``*_pb2_grpc.py`` imports
``wse_contracts.embedding.embedding_pb2`` (absolute, inside the package) instead of a top-level ``embedding_pb2``.
"""

from __future__ import annotations

import argparse
import filecmp
import sys
import tempfile
from pathlib import Path

from grpc_tools import protoc

ROOT = Path(__file__).resolve().parent.parent
PROTO = ROOT / "proto" / "embedding.proto"
PACKAGE = "wse_contracts/embedding"
SOURCES = ROOT / "libs" / "contracts" / "src"
GENERATED = ("embedding_pb2.py", "embedding_pb2.pyi", "embedding_pb2_grpc.py")


def generate(out: Path) -> None:
    (out / PACKAGE).mkdir(parents=True, exist_ok=True)
    args = [
        "grpc_tools.protoc",
        f"-I{PACKAGE}={PROTO.parent}",
        f"--python_out={out}",
        f"--pyi_out={out}",
        f"--grpc_python_out={out}",
        str(PROTO),
    ]
    if protoc.main(args) != 0:
        raise SystemExit("protoc failed")


def check() -> int:
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        generate(Path(tmp))
        stale = [
            name
            for name in GENERATED
            if not (SOURCES / PACKAGE / name).is_file()
            or not filecmp.cmp(Path(tmp) / PACKAGE / name, SOURCES / PACKAGE / name, shallow=False)
        ]
    if stale:
        sys.stderr.write(f"generated code is out of date: {', '.join(stale)}; run `uv run poe proto`\n")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare instead of writing")
    if parser.parse_args().check:
        return check()
    generate(SOURCES)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
