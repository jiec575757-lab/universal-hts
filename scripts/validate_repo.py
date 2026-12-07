#!/usr/bin/env python3
"""Validate matphys-skills repository structure, SKILL.md frontmatter, manifest.json, and relative links."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"
REQUIRED_MANIFEST_KEYS = {"name", "version", "category", "description", "compat"}


def parse_frontmatter(md_path: Path) -> dict[str, str]:
    text = md_path.read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    if not m:
        raise ValueError(f"{md_path}: missing YAML frontmatter block")
    block = m.group(1)
    result: dict[str, str] = {}
    current_key = None
    for line in block.splitlines():
        if re.match(r"^[A-Za-z0-9_-]+:\s*", line):
            k, v = line.split(":", 1)
            current_key = k.strip()
            result[current_key] = v.strip().lstrip(">-").strip()
        elif current_key and line.startswith((" ", "\t")):
            result[current_key] = (result[current_key] + " " + line.strip()).strip()
    return result


def check_relative_links(md_path: Path, errors: list[str]) -> None:
    text = md_path.read_text(encoding="utf-8")
    # Strip fenced code blocks to avoid checking template snippets
    cleaned = re.sub(r"```.*?```", "", text, flags=re.S)
    for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", cleaned):
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        rel = target.split("#", 1)[0].strip()
        if not rel or "<" in rel or ">" in rel:
            continue
        resolved = (md_path.parent / rel).resolve()
        if not resolved.exists():
            errors.append(f"Broken relative link in {md_path.relative_to(ROOT)}: {target}")


def main() -> int:
    errors: list[str] = []
    if not SKILLS_DIR.is_dir():
        print("FAIL: skills/ directory not found", file=sys.stderr)
        return 1

    skill_dirs = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())
    if not skill_dirs:
        print("FAIL: no skills found under skills/", file=sys.stderr)
        return 1

    for sdir in skill_dirs:
        sname = sdir.name
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", sname):
            errors.append(f"Skill folder name must be lowercase hyphenated: {sname}")

        skill_md = sdir / "SKILL.md"
        manifest_json = sdir / "manifest.json"
        if not skill_md.is_file():
            errors.append(f"Missing SKILL.md in {sname}")
        else:
            try:
                fm = parse_frontmatter(skill_md)
                if fm.get("name") != sname:
                    errors.append(f"{sname}/SKILL.md frontmatter name '{fm.get('name')}' != directory '{sname}'")
                if len(fm.get("description", "")) < 20:
                    errors.append(f"{sname}/SKILL.md frontmatter description too short")
            except Exception as exc:
                errors.append(str(exc))
            check_relative_links(skill_md, errors)

        if not manifest_json.is_file():
            errors.append(f"Missing manifest.json in {sname}")
        else:
            try:
                man = json.loads(manifest_json.read_text(encoding="utf-8"))
                missing = REQUIRED_MANIFEST_KEYS - set(man.keys())
                if missing:
                    errors.append(f"{sname}/manifest.json missing keys: {sorted(missing)}")
                if man.get("name") != sname:
                    errors.append(f"{sname}/manifest.json name '{man.get('name')}' != directory '{sname}'")
            except Exception as exc:
                errors.append(f"{sname}/manifest.json invalid JSON: {exc}")

    for top_md in (ROOT / "README.md", ROOT / "README.zh-CN.md"):
        if top_md.is_file():
            check_relative_links(top_md, errors)

    if errors:
        print("REPOSITORY VALIDATION FAILED:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print(f"OK: validated {len(skill_dirs)} skills ({', '.join(p.name for p in skill_dirs)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
