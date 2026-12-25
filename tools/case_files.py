"""Storage of the telegrams and reference values under tests/data, one case per line as JSON."""

import json
from collections.abc import Iterable
from pathlib import Path

type CaseName = str
type Telegrams = dict[CaseName, bytes]

DATA_DIRECTORY = Path(__file__).resolve().parent.parent / "tests" / "data"
RECORDED = DATA_DIRECTORY / "recorded.jsonl"
SYNTHETIC = DATA_DIRECTORY / "synthetic.jsonl"
REFERENCE = DATA_DIRECTORY / "reference.jsonl"


def write_rows(target: Path, rows: Iterable[dict[str, object]]) -> None:
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    target.write_text(text, encoding="utf-8", newline="\n")


def write_telegrams(target: Path, telegrams: Telegrams) -> None:
    write_rows(target, ({"case": case, "telegram": data.hex()} for case, data in telegrams.items()))


def load_telegrams(source: Path) -> Telegrams:
    rows = map(json.loads, source.read_text(encoding="utf-8").splitlines())
    return {row["case"]: bytes.fromhex(row["telegram"]) for row in rows}
