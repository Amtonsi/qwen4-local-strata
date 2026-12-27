"""Import every installed Kimi skill into Strata's local catalogue on F:."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil

STRATA = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64")
OUT = STRATA / "serve" / "kimi_skills"
BASE = (Path.home() / "AppData/Roaming/kimi-desktop/daimon-share/daimon/skills")
PLUGINS = (Path.home() / "AppData/Roaming/kimi-desktop/daimon-share/daimon/runtime/kimi-code/home/plugins/managed")
STOP = {"this", "that", "with", "from", "when", "your", "their", "using", "use", "and", "for", "the", "которые", "который", "для", "или", "это", "как", "при", "навык", "навыки", "skill", "skills"}


def meta(path):
    text = path.read_text(encoding="utf-8")
    title = path.parent.name
    description = ""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end > 0:
            front = text[3:end]
            name = re.search(r"^name:\s*(.+)$", front, re.M)
            desc = re.search(r"^description:\s*(.+)$", front, re.M)
            if name:
                title = name.group(1).strip().strip('"\'')
            if desc:
                description = desc.group(1).strip().strip('"\'')
    if not description:
        match = re.search(r"^#\s+(.+)$", text, re.M)
        if match:
            title = match.group(1).strip()
        paragraphs = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith(("#", "---", "name:", "description:"))]
        description = paragraphs[0] if paragraphs else title
    keywords = []
    raw = re.split(r"[^a-zA-Zа-яА-Я0-9]+", (title + " " + path.parent.name + " " + description).casefold())
    for word in raw:
        if len(word) >= 3 and word not in STOP and word not in keywords:
            keywords.append(word)
    return title, description[:1200], keywords[:40], text


def main():
    entries = []
    sources = []
    if BASE.is_dir():
        sources.append(("kimi", BASE))
    if PLUGINS.is_dir():
        for plugin in sorted(PLUGINS.iterdir(), key=lambda p: p.name):
            if (plugin / "skills").is_dir():
                sources.append((plugin.name, plugin / "skills"))
    OUT.mkdir(parents=True, exist_ok=True)
    for provider, root in sources:
        for source in sorted(root.glob("*/SKILL.md")):
            ident = f"{provider}__{source.parent.name}"
            target = OUT / ident
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(source.parent, target, ignore=shutil.ignore_patterns(".git", "__pycache__", ".venv", "node_modules"))
            title, description, keywords, _ = meta(source)
            entries.append({
                "id": ident,
                "title": title,
                "description": description,
                "keywords": keywords,
                "instructions_file": f"{ident}/SKILL.md",
                "provider": provider,
                "plugin_required": provider not in ("kimi", "superpowers"),
                "fallback": ("В Strata доступны инструкции навыка, но его внешний плагин не подключён. "
                             "Не заявляй выполненное действие без доступного инструмента."),
            })
    entries.sort(key=lambda item: item["id"])
    (OUT / "manifest.json").write_text(json.dumps({"skills": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"imported": len(entries), "providers": sorted({item['provider'] for item in entries})}, ensure_ascii=False))


if __name__ == "__main__":
    main()
