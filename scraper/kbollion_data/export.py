"""Export reviewed cards to web/public/cards/YYYY-MM-DD.json.

Answers are XOR+base64 encoded (light obfuscation, not security). Must match web/src/lib/encode.ts.
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

KEY = b"kbo-trivia"
VALID_TIERS = {1, 2, 3, 4, 5}


def encode_answers(answers: list[dict]) -> str:
    raw = json.dumps(answers, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(bytes(b ^ KEY[i % len(KEY)] for i, b in enumerate(raw))).decode("ascii")


def decode_answers(payload: str) -> list[dict]:
    raw = base64.b64decode(payload)
    return json.loads(bytes(b ^ KEY[i % len(KEY)] for i, b in enumerate(raw)).decode("utf-8"))


def validate(card: dict) -> None:
    assert len(card["date"]) == 10, "date must be YYYY-MM-DD"
    seen_prompts = set()
    for p in card["prompts"]:
        assert p["id"] not in seen_prompts, f"duplicate prompt id {p['id']}"
        seen_prompts.add(p["id"])
        assert p["text"].get("ko") and p["text"].get("en"), f"{p['id']}: needs ko and en text"
        ids = set()
        for a in p["answers"]:
            assert a["id"] not in ids, f"{p['id']}: duplicate answer id {a['id']}"
            ids.add(a["id"])
            assert a["tier"] in VALID_TIERS, f"{p['id']}/{a['id']}: bad tier"
            assert a["names"], f"{p['id']}/{a['id']}: needs at least one name"


def encode_card(card: dict) -> dict:
    validate(card)
    out = {"date": card["date"], "prompts": []}
    if card.get("sample"):
        out["sample"] = True
    for p in card["prompts"]:
        out["prompts"].append({"id": p["id"], "text": p["text"], "payload": encode_answers(p["answers"])})
    return out


def write_card(card: dict, cards_dir: Path) -> Path:
    cards_dir.mkdir(parents=True, exist_ok=True)
    path = cards_dir / f"{card['date']}.json"
    path.write_text(json.dumps(encode_card(card), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    dates = sorted(p.stem for p in cards_dir.glob("????-??-??.json"))
    (cards_dir / "index.json").write_text(json.dumps({"dates": dates}, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("card", type=Path, help="plain (unencoded) card JSON")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[2] / "web/public/cards")
    args = ap.parse_args()
    card = json.loads(args.card.read_text(encoding="utf-8"))
    print(write_card(card, args.out))


if __name__ == "__main__":
    main()
