"""Генерирует (или проверяет) Python-код ``proto/embedding.proto`` в ``libs/contracts`` (решение D5).

    uv run poe proto         # перегенерировать
    uv run poe proto-check   # выход 1, если закоммиченный код отличается от того, что генерирует .proto

Include path отображает ``proto/`` на пакет ``wse_contracts/embedding``, чтобы сгенерированный ``*_pb2_grpc.py``
импортировал ``wse_contracts.embedding.embedding_pb2`` (абсолютно, внутри пакета), а не ``embedding_pb2`` верхнего
уровня.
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
