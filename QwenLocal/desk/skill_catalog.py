"""Validated, deterministic selection of one local skill per request."""

from functools import lru_cache
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIRED = {
    "id",
    "role",
    "title",
    "version",
    "keywords",
    "instructions_file",
    "capabilities",
    "fallback",
    "source",
    "test_prompt",
    "default",
}
ROLES = {"auto", "cyber", "design", "code", "business"}


@lru_cache(maxsize=1)
def manifest(root=ROOT):
    root = Path(root)
    data = json.loads((root / "skills" / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("skills"), list):
        raise ValueError("Skill manifest must contain a skills list")
    seen = set()
    for item in data["skills"]:
        if not isinstance(item, dict) or set(item) != REQUIRED:
            raise ValueError("Invalid skill fields")
        if (
            not isinstance(item["id"], str)
            or not item["id"]
            or item["id"] in seen
        ):
            raise ValueError("Duplicate or empty skill id")
        if (
            item["role"] not in ROLES
            or not isinstance(item["version"], int)
            or item["version"] < 1
        ):
            raise ValueError("Invalid skill role or version")
        if not isinstance(item["keywords"], list) or not all(
            isinstance(word, str) and word for word in item["keywords"]
        ):
            raise ValueError("Invalid skill keywords")
        if not isinstance(item["default"], bool):
            raise ValueError("Invalid default flag")
        relative = Path(item["instructions_file"])
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or relative.suffix != ".md"
        ):
            raise ValueError("Unsafe instruction path")
        text = (root / "skills" / relative).read_text(encoding="utf-8")
        if not text.strip() or len(text) > 2400:
            raise ValueError("Instruction size must be 1..2400 characters")
        for key in ("title", "fallback", "source", "test_prompt"):
            if not isinstance(item[key], str) or not item[key].strip():
                raise ValueError("Empty skill text")
        if not isinstance(item["capabilities"], list) or not all(
            isinstance(capability, str) for capability in item["capabilities"]
        ):
            raise ValueError("Invalid skill capabilities")
        seen.add(item["id"])
    if sum(item["default"] for item in data["skills"]) != 1:
        raise ValueError("Manifest must have exactly one default skill")
    return data["skills"]


def select(role, question, root=ROOT):
    if role not in ROLES:
        role = "auto"
    entries = manifest(root)
    scoped = [
        item
        for item in entries
        if role == "auto" or item["role"] == role or item["role"] == "auto"
    ]
    if not scoped:
        raise ValueError("No skill for role")
    query = str(question).casefold()

    scored = [
        (sum(query.count(word.casefold()) for word in item["keywords"]), item)
        for item in scoped
    ]
    if max(matches for matches, _ in scored) == 0:
        return next(item for item in scoped if item["default"])

    def score(pair):
        matches, item = pair
        return matches, not item["default"], -entries.index(item)

    return max(scored, key=score)[1]


def instructions(role, question, legacy, root=ROOT):
    root = Path(root)
    base = legacy.get(role, legacy.get("auto", "")).strip()
    if not (root / "skills" / "manifest.json").is_file():
        return base
    item = select(role, question, root)
    text = (root / "skills" / item["instructions_file"]).read_text(
        encoding="utf-8"
    ).strip()
    return (
        base
        + ("\n" if base and text else "")
        + text
        + "\nЕсли инструмент недоступен: "
        + item["fallback"]
    )
