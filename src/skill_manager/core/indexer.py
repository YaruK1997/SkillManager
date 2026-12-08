"""Index.md parsing, skill auditing, and atomic completion engine."""

import difflib
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import yaml

from skill_manager.core.scanner import parse_yaml_frontmatter
from skill_manager.models import AuditResult


DEFAULT_REQUIRED_FIELDS = ["name", "description"]
DEFAULT_REQUIRED_SECTIONS = ["When to Use", "Instructions"]
DEFAULT_RECOMMENDED_DIRS = ["scripts", "references"]

CANONICAL_STANDARD_SECTIONS = ("When to Use", "Instructions", "Overview", "Examples", "References")

DIR_META_HEADINGS = {
    "recommended directories",
    "required directories",
    "directory structure",
    "建議目錄",
    "必要目錄",
    "目錄結構",
}

FIELD_META_HEADINGS = {
    "required fields",
    "frontmatter",
    "必要欄位",
}

META_HEADINGS_ALL = DIR_META_HEADINGS | FIELD_META_HEADINGS | {
    "required structure",
    "metadata",
    "specification",
    "schema",
    "前置資訊",
    "規格說明",
}

SECTION_SYNONYM_GROUPS: List[Set[str]] = [
    {"when to use", "使用時機", "適用情境"},
    {"instructions", "操作指南", "執行步驟", "使用說明"},
    {"overview", "概覽", "總覽", "簡介"},
    {"examples", "範例", "使用範例"},
    {"references", "參考資料", "參考"},
]


class IndexSchemaError(Exception):
    """Raised when index.md is invalid or cannot be parsed."""
    pass


def strip_markdown_code_blocks(text: str) -> str:
    """Remove fenced code blocks and HTML comments from markdown text."""
    # Remove fenced code blocks (``` or ~~~) even if unclosed at EOF
    cleaned = re.sub(r"(?ms)^[ \t]*(```|~~~).*?(?:^\1[ \t]*$|\Z)", "", text)
    # Remove HTML comments
    cleaned = re.sub(r"<!--.*?-->", "", cleaned, flags=re.DOTALL)
    return cleaned


def _clean_heading_title(raw_title: str) -> str:
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", raw_title)
    t = re.sub(r"\*([^*]+)\*", r"\1", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    return t.strip()


def extract_markdown_headings(text: str) -> List[str]:
    """Extract clean markdown heading titles (ATX headings # to ###), stripping code blocks."""
    clean_text = strip_markdown_code_blocks(text)
    raw_headings = re.findall(r"^[ \t]*#{1,3}[ \t]+(.+?)[ \t]*#*[ \t]*$", clean_text, flags=re.MULTILINE)
    cleaned = []
    for h in raw_headings:
        t = _clean_heading_title(h)
        if t:
            cleaned.append(t)
    return cleaned


def is_section_matching(target_sec: str, existing_heading: str) -> bool:
    """Check if an existing heading matches target_sec with high precision (bilingual)."""
    sec_norm = target_sec.strip().lower()
    head_norm = existing_heading.strip().lower()

    if not sec_norm or not head_norm:
        return False

    # Reject headings containing English or CJK negative qualifiers
    if re.search(r"\b(not|no|without|unrelated|anti)\b", head_norm):
        return False
    if re.search(r"(?:^|[\s（(【「:：])(?:非|不|無)(?=[\u4e00-\u9fffA-Za-z])", head_norm):
        return False

    # Exact match after normalization
    if head_norm == sec_norm:
        return True

    # Collect target and any bilingual synonyms
    candidates: Set[str] = {sec_norm}
    for group in SECTION_SYNONYM_GROUPS:
        if sec_norm in group:
            candidates.update(group)

    for cand in candidates:
        if head_norm == cand:
            return True
        if cand.isascii():
            if re.search(rf"\b{re.escape(cand)}\b", head_norm):
                return True
        else:
            if cand in head_norm:
                return True

    return False


def _validate_dir_name(dir_name: str) -> str:
    """Ensure a recommended directory name is a single safe relative folder name (CWE-22)."""
    if not isinstance(dir_name, str) or not dir_name.strip():
        raise IndexSchemaError("INVALID_INDEX_SCHEMA: recommended directory names must be non-empty strings")
    cleaned = dir_name.strip()
    if (
        cleaned in (".", "..")
        or cleaned.startswith(("/", "\\"))
        or (len(cleaned) >= 2 and cleaned[1] == ":")
        or "/" in cleaned
        or "\\" in cleaned
        or ".." in cleaned
    ):
        raise IndexSchemaError(f"INVALID_INDEX_SCHEMA: unsafe recommended directory '{dir_name}'")
    return cleaned


def _extract_frontmatter_raw(content: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """Parse optional YAML frontmatter strictly for index.md schema definitions."""
    lines = content.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None, content

    yaml_lines: List[str] = []
    body_start = -1
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            body_start = idx + 1
            break
        yaml_lines.append(lines[idx])

    if body_start == -1:
        return None, content

    try:
        parsed = yaml.safe_load("".join(yaml_lines))
    except yaml.YAMLError as exc:
        raise IndexSchemaError(f"INVALID_INDEX_SCHEMA: invalid YAML frontmatter: {exc}") from exc

    if parsed is None:
        parsed = {}
    if not isinstance(parsed, dict):
        raise IndexSchemaError("INVALID_INDEX_SCHEMA: frontmatter must be a YAML mapping")

    return parsed, "".join(lines[body_start:])


def _extract_bullet_items_under_headings(clean_body: str, target_headings: Set[str]) -> Optional[List[str]]:
    """Extract bulleted list items beneath matching headings until the next heading."""
    lines = clean_body.splitlines()
    heading_re = re.compile(r"^[ \t]*(#{1,3})[ \t]+(.+?)[ \t]*#*[ \t]*$")
    bullet_re = re.compile(r"^[ \t]*(?:[-*+]|\d+\.)[ \t]+(.+)$")

    collecting = False
    found_heading = False
    items: List[str] = []

    for line in lines:
        hm = heading_re.match(line)
        if hm:
            title = _clean_heading_title(hm.group(2)).lower()
            if title in target_headings:
                found_heading = True
                collecting = True
            else:
                collecting = False
            continue

        if collecting:
            bm = bullet_re.match(line)
            if bm:
                raw_item = bm.group(1).strip()
                # Strip markdown emphasis/backticks and trailing inline note, preserving leading '/' for CWE-22 check
                cleaned = re.split(r"\s+[—\-:(（]", raw_item, maxsplit=1)[0].strip().strip("`*\"' ")
                if len(cleaned) > 1 and cleaned.endswith("/"):
                    cleaned = cleaned.rstrip("/")
                if cleaned:
                    items.append(cleaned)

    if not found_heading:
        return None
    return items


def parse_index_schema(index_path: Path) -> Dict[str, Any]:
    """Parse index.md or specification guide to extract flexible required fields, sections, and dirs."""
    if not index_path.exists() or not index_path.is_file():
        raise FileNotFoundError(f"Index file not found: {index_path}")

    try:
        content = index_path.read_text(encoding="utf-8")
    except Exception as e:
        raise IndexSchemaError(f"Cannot read index file: {e}") from e

    if not content.strip():
        raise IndexSchemaError("INVALID_INDEX_SCHEMA: unable to parse section headers from index.md")

    fm, body = _extract_frontmatter_raw(content)

    fm_fields: Optional[List[str]] = None
    fm_sections: Optional[List[str]] = None
    fm_dirs: Optional[List[str]] = None

    if fm is not None:
        if "required_fields" in fm:
            raw_fields = fm["required_fields"]
            if not isinstance(raw_fields, list) or not all(isinstance(x, str) and x.strip() for x in raw_fields):
                raise IndexSchemaError("INVALID_INDEX_SCHEMA: 'required_fields' must be a list of non-empty strings")
            fm_fields = [x.strip() for x in raw_fields]

        if "required_sections" in fm:
            raw_secs = fm["required_sections"]
            if not isinstance(raw_secs, list) or not raw_secs or not all(isinstance(x, str) and x.strip() for x in raw_secs):
                raise IndexSchemaError("INVALID_INDEX_SCHEMA: 'required_sections' must be a non-empty list of strings")
            fm_sections = [x.strip() for x in raw_secs]

        if "recommended_dirs" in fm:
            raw_dirs = fm["recommended_dirs"]
            if not isinstance(raw_dirs, list) or not all(isinstance(x, str) for x in raw_dirs):
                raise IndexSchemaError("INVALID_INDEX_SCHEMA: 'recommended_dirs' must be a list of strings")
            fm_dirs = [_validate_dir_name(d) for d in raw_dirs]

    clean_body = strip_markdown_code_blocks(body)
    heading_matches = re.findall(r"^[ \t]*(#{1,3})[ \t]+(.+?)[ \t]*#*[ \t]*$", clean_body, flags=re.MULTILINE)
    headings_with_levels: List[Tuple[int, str]] = []
    for hashes, raw_title in heading_matches:
        title = _clean_heading_title(raw_title)
        if title:
            headings_with_levels.append((len(hashes), title))

    if fm_sections is None and not headings_with_levels:
        raise IndexSchemaError("INVALID_INDEX_SCHEMA: unable to parse section headers from index.md")

    # Resolve required_fields
    if fm_fields is not None:
        required_fields = fm_fields
    else:
        body_fields = _extract_bullet_items_under_headings(clean_body, FIELD_META_HEADINGS)
        required_fields = body_fields if body_fields else list(DEFAULT_REQUIRED_FIELDS)

    # Resolve recommended_dirs
    if fm_dirs is not None:
        recommended_dirs = fm_dirs
    else:
        body_dirs = _extract_bullet_items_under_headings(clean_body, DIR_META_HEADINGS)
        if body_dirs is not None:
            if len(body_dirs) == 1 and body_dirs[0].lower() in ("none", "無"):
                recommended_dirs = []
            elif len(body_dirs) == 0:
                recommended_dirs = []
            else:
                recommended_dirs = [_validate_dir_name(d) for d in body_dirs]
        else:
            recommended_dirs = list(DEFAULT_RECOMMENDED_DIRS)

    # Resolve required_sections
    if fm_sections is not None:
        required_sections = fm_sections
    else:
        has_subheadings = any(lvl >= 2 for lvl, _ in headings_with_levels)
        required_sections = []
        for lvl, title in headings_with_levels:
            if has_subheadings and lvl == 1:
                continue
            if title.lower() in META_HEADINGS_ALL:
                continue

            matched_canonical = None
            for target in CANONICAL_STANDARD_SECTIONS:
                if target.lower() in title.lower():
                    matched_canonical = target
                    break

            sec_name = matched_canonical or title
            if sec_name not in required_sections:
                required_sections.append(sec_name)

        if not required_sections:
            required_sections = list(DEFAULT_REQUIRED_SECTIONS)

    return {
        "required_fields": required_fields,
        "required_sections": required_sections,
        "recommended_dirs": recommended_dirs,
    }


def _discover_parent_index_path(skill_dir: Path) -> Optional[Path]:
    """Search parent and grandparent directories for a default index.md specification."""
    resolved = skill_dir.resolve()
    for candidate_dir in (resolved.parent, resolved.parent.parent):
        candidate = candidate_dir / "index.md"
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def audit_skill(
    skill_dir: Path,
    index_path: Optional[Path] = None,
    allow_empty: bool = False,
) -> AuditResult:
    """Audit target skill directory against index.md specifications."""
    if not skill_dir.exists() or not skill_dir.is_dir():
        raise FileNotFoundError(f"Target skill directory not found: {skill_dir}")

    # Determine schema first so it is available for empty dir or existing dir
    schema = {
        "required_fields": DEFAULT_REQUIRED_FIELDS,
        "required_sections": DEFAULT_REQUIRED_SECTIONS,
        "recommended_dirs": DEFAULT_RECOMMENDED_DIRS,
    }
    if index_path is not None:
        if index_path.exists():
            schema = parse_index_schema(index_path)
    else:
        auto_index = _discover_parent_index_path(skill_dir)
        if auto_index is not None:
            try:
                schema = parse_index_schema(auto_index)
            except IndexSchemaError as exc:
                sys.stderr.write(f"[WARN] Ignoring invalid auto-discovered index.md at {auto_index}: {exc}\n")

    # Check if directory has any files
    entries = list(skill_dir.iterdir())
    if not entries:
        if not allow_empty:
            raise ValueError("TARGET_DIR_EMPTY: Directory contains no files.")
        # When allow_empty=True, treat empty directory as fully missing for completion
        missing_fields = list(schema["required_fields"])
        missing_sections = list(schema["required_sections"])
        missing_dirs = list(schema.get("recommended_dirs", DEFAULT_RECOMMENDED_DIRS))
        diff = generate_skeleton_skill_md(
            skill_name=skill_dir.name,
            missing_fields=missing_fields,
            missing_sections=missing_sections,
            original_content="",
        )
        return AuditResult(
            is_compliant=False,
            missing_fields=missing_fields,
            missing_sections=missing_sections,
            missing_dirs=missing_dirs,
            diff_content=diff,
            details={"has_skill_md": False, "is_empty_dir": True},
        )

    skill_md = skill_dir / "SKILL.md"
    missing_fields: List[str] = []
    missing_sections: List[str] = []
    missing_dirs: List[str] = []

    # Check recommended subdirectories
    for d_name in schema.get("recommended_dirs", DEFAULT_RECOMMENDED_DIRS):
        sub_d = skill_dir / d_name
        if not sub_d.exists() or not sub_d.is_dir():
            missing_dirs.append(d_name)

    if not skill_md.exists():
        missing_fields = list(schema["required_fields"])
        missing_sections = list(schema["required_sections"])
        diff = generate_skeleton_skill_md(
            skill_name=skill_dir.name,
            missing_fields=missing_fields,
            missing_sections=missing_sections,
            original_content="",
        )
        return AuditResult(
            is_compliant=False,
            missing_fields=missing_fields,
            missing_sections=missing_sections,
            missing_dirs=missing_dirs,
            diff_content=diff,
            details={"has_skill_md": False},
        )

    # Parse existing SKILL.md
    meta, body = parse_yaml_frontmatter(skill_md)

    for field in schema.get("required_fields", DEFAULT_REQUIRED_FIELDS):
        if field not in meta or not str(meta[field]).strip():
            missing_fields.append(field)

    # Check sections in body using code-block stripped headings and precise matching
    existing_headings = extract_markdown_headings(body)

    for sec in schema.get("required_sections", DEFAULT_REQUIRED_SECTIONS):
        if not any(is_section_matching(sec, eh) for eh in existing_headings):
            missing_sections.append(sec)

    is_compliant = (len(missing_fields) == 0 and len(missing_sections) == 0 and len(missing_dirs) == 0)

    diff_content = ""
    if not is_compliant:
        original_text = skill_md.read_text(encoding="utf-8", errors="replace")
        diff_content = generate_skeleton_skill_md(
            skill_name=meta.get("name") or skill_dir.name,
            missing_fields=missing_fields,
            missing_sections=missing_sections,
            original_content=original_text,
        )

    return AuditResult(
        is_compliant=is_compliant,
        missing_fields=missing_fields,
        missing_sections=missing_sections,
        missing_dirs=missing_dirs,
        diff_content=diff_content,
        details={"existing_fields": list(meta.keys())},
    )


def build_completed_skill_md(
    original_content: str,
    skill_name: str,
    missing_fields: List[str],
    missing_sections: List[str],
) -> str:
    """Build completed SKILL.md content, intelligently patching frontmatter and appending missing sections."""
    lines = original_content.splitlines(keepends=True)
    if not lines or not original_content.strip():
        # Completely new file
        res = [
            "---\n",
            f"name: {skill_name}\n",
            f"description: Skill description for {skill_name}\n",
            "---\n\n",
            f"# {skill_name}\n\n",
        ]
        for sec in missing_sections:
            res.append(f"## {sec}\n\nAdd details here.\n\n")
        return "".join(res)

    # Check if file starts with YAML frontmatter delimiter
    has_frontmatter = lines[0].strip() == "---"
    closing_idx = -1
    if has_frontmatter:
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                closing_idx = idx
                break

    if not has_frontmatter or closing_idx == -1:
        # File has NO valid frontmatter header -> Prepend frontmatter
        fm_lines = ["---\n"]
        name_val = skill_name
        desc_val = f"Skill description for {skill_name}"
        fm_lines.append(f"name: {name_val}\n")
        fm_lines.append(f"description: {desc_val}\n")
        for field in missing_fields:
            if field not in ("name", "description"):
                fm_lines.append(f"{field}: Auto-completed {field}\n")
        fm_lines.append("---\n\n")

        new_content = fm_lines + list(lines)
    else:
        # File has frontmatter: lines[0] is opening '---', lines[closing_idx] is closing '---'
        # Patch or insert missing fields inside frontmatter
        fm_inner = list(lines[1:closing_idx])
        for field in missing_fields:
            val = skill_name if field == "name" else f"Skill description for {skill_name}"
            target_line = f"{field}: {val}\n"
            # Check if field key exists in frontmatter (e.g. empty or whitespace value)
            for i, l in enumerate(fm_inner):
                if re.match(rf"^\s*{re.escape(field)}\s*:", l):
                    fm_inner[i] = target_line
                    break
            else:
                # Append before closing delimiter
                fm_inner.append(target_line)

        new_content = [lines[0]] + fm_inner + list(lines[closing_idx:])

    # Handle missing sections in body
    if missing_sections:
        if not new_content[-1].endswith("\n"):
            new_content[-1] += "\n"
        new_content.append("\n")
        for sec in missing_sections:
            new_content.append(f"## {sec}\n\nAdd details here.\n\n")

    return "".join(new_content)


def generate_skeleton_skill_md(
    skill_name: str,
    missing_fields: List[str],
    missing_sections: List[str],
    original_content: str,
) -> str:
    """Generate proposed content and compute Unified Diff."""
    completed_text = build_completed_skill_md(
        original_content=original_content,
        skill_name=skill_name,
        missing_fields=missing_fields,
        missing_sections=missing_sections,
    )

    orig_lines = original_content.splitlines(keepends=True)
    comp_lines = completed_text.splitlines(keepends=True)
    diff = difflib.unified_diff(
        orig_lines,
        comp_lines,
        fromfile="SKILL.md (current)",
        tofile="SKILL.md (completed)",
    )
    return "".join(diff)


def complete_skill(
    skill_dir: Path,
    index_path: Optional[Path] = None,
    dry_run: bool = True,
    allow_empty: bool = True,
) -> Tuple[bool, str, List[str]]:
    """Complete missing sections and directories in target skill.
    
    Returns (success, diff_string, list_of_modified_files).
    """
    audit = audit_skill(skill_dir, index_path=index_path, allow_empty=allow_empty)
    if audit.is_compliant:
        return True, "", []

    modified_files: List[str] = []
    skill_md = skill_dir / "SKILL.md"

    # Compute target content
    original_text = skill_md.read_text(encoding="utf-8") if skill_md.exists() else ""
    meta, _ = parse_yaml_frontmatter(skill_md) if skill_md.exists() else ({}, "")

    skill_name = meta.get("name") or skill_dir.name
    diff_text = generate_skeleton_skill_md(
        skill_name=skill_name,
        missing_fields=audit.missing_fields,
        missing_sections=audit.missing_sections,
        original_content=original_text,
    )

    if dry_run:
        # Dry-run: do not modify disk
        return True, diff_text, [str(skill_md)]

    # Actual modification with atomic write
    try:
        # 1. Create missing directories (with CWE-22 Path Traversal guard)
        resolved_root = skill_dir.resolve()
        for d in audit.missing_dirs:
            target_sub = (skill_dir / d).resolve()
            if not target_sub.is_relative_to(resolved_root):
                raise ValueError(f"PATH_TRAVERSAL_BLOCKED: '{d}' escapes skill root directory")
            target_sub.mkdir(parents=True, exist_ok=True)
            keep_file = target_sub / ".gitkeep"
            if not keep_file.exists():
                keep_file.write_text("", encoding="utf-8")
                modified_files.append(str(keep_file))

        # 2. Complete SKILL.md using atomic write
        completed_text = build_completed_skill_md(
            original_content=original_text,
            skill_name=skill_name,
            missing_fields=audit.missing_fields,
            missing_sections=audit.missing_sections,
        )

        tmp_file = skill_dir / f"SKILL.md.tmp.{os.getpid()}"
        try:
            tmp_file.write_text(completed_text, encoding="utf-8")
            # Atomic replacement
            tmp_file.replace(skill_md)
            modified_files.append(str(skill_md))
        finally:
            if tmp_file.exists():
                try:
                    tmp_file.unlink()
                except OSError:
                    pass

        return True, diff_text, modified_files
    except PermissionError as pe:
        raise PermissionError(f"WRITE_PERMISSION_DENIED: {skill_dir}") from pe
