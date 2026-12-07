#!/usr/bin/env python3
"""Zero-dependency Python 3.9+ stdlib fallback CLI for SkillManager Marketplace plugin."""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

VERSION = "0.4.0"
ENGINE_TAG = "fallback_stdlib"
INSTALL_HINT = "uv tool install skill-manager"

DEFAULT_REQUIRED_FIELDS = ["name", "description"]
DEFAULT_REQUIRED_SECTIONS = ["When to Use", "Instructions"]
DEFAULT_RECOMMENDED_DIRS = ["scripts", "references"]
WORKSPACE_AGENT_ROOTS = (".agents", ".agent", "_agents", "_agent")
WORKSPACE_SKILL_SUBDIRS = ("skills", "plugins")
MAX_WORKFLOW_FILE_SIZE = 5 * 1024 * 1024
SKILL_ALIASES = {
    "tdd": "test-driven-development",
    "pwg": "PWG",
}

FULL_ENGINE_SUBCOMMANDS = ("complete", "mode", "track", "search", "tui", "config")


class IndexSchemaError(Exception):
    """Raised when an explicit index.md specification cannot be parsed."""


def _emit_json(payload: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _emit_full_engine_required(command: str) -> int:
    _emit_json(
        {
            "error": "FULL_ENGINE_REQUIRED",
            "command": command,
            "install_hint": INSTALL_HINT,
            "engine": ENGINE_TAG,
        }
    )
    return 10


def _parse_simple_frontmatter(skill_md: Path) -> Tuple[Dict[str, Any], str]:
    """Parse simple single-line YAML frontmatter using stdlib only."""
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text

    closing_idx = -1
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            closing_idx = idx
            break
    if closing_idx == -1:
        return {}, text

    meta: Dict[str, Any] = {}
    current_key: Optional[str] = None
    for raw_line in lines[1:closing_idx]:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" in raw_line and not raw_line.startswith((" ", "\t", "-")):
            key, val = raw_line.split(":", 1)
            key = key.strip()
            val_str = val.strip()
            current_key = key
            if val_str in (">-", ">", "|", "|-", ""):
                meta[key] = ""
                continue
            if (val_str.startswith('"') and val_str.endswith('"')) or (
                val_str.startswith("'") and val_str.endswith("'")
            ):
                val_str = val_str[1:-1]
            elif val_str.lower() == "true":
                meta[key] = True
                continue
            elif val_str.lower() == "false":
                meta[key] = False
                continue
            meta[key] = val_str
        elif current_key and isinstance(meta.get(current_key), str) and raw_line.startswith((" ", "\t")):
            prev = meta[current_key]
            meta[current_key] = f"{prev} {stripped}".strip() if prev else stripped

    body = "".join(lines[closing_idx + 1 :])
    return meta, body


def _get_default_platform_paths() -> Dict[str, List[Path]]:
    home = Path.home()
    return {
        "claude": [home / ".claude" / "skills", home / ".claude" / "plugins"],
        "antigravity": [
            home / ".gemini" / "antigravity" / "skills",
            home / ".gemini" / "antigravity" / "builtin" / "skills",
            home / ".gemini" / "config" / "skills",
            home / ".gemini" / "config" / "plugins",
        ],
        "codex": [home / ".codex" / "skills", home / ".copilot" / "skills"],
        "cursor": [home / ".cursor" / "skills"],
    }


def _discover_workspace_skill_paths(
    start_dir: Optional[Path] = None, max_upward_levels: int = 10
) -> List[Path]:
    if max_upward_levels <= 0:
        return []
    current = (start_dir or Path.cwd()).resolve()
    discovered: List[Path] = []
    seen: Set[Path] = set()

    for _ in range(max_upward_levels):
        for root_name in WORKSPACE_AGENT_ROOTS:
            agent_dir = current / root_name
            if not agent_dir.is_dir():
                continue
            for sub_name in WORKSPACE_SKILL_SUBDIRS:
                cand = agent_dir / sub_name
                if cand.exists() and cand.is_dir():
                    resolved = cand.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        discovered.append(resolved)
        if (current / ".git").exists():
            break
        parent = current.parent
        if parent == current:
            break
        current = parent
    return discovered


def _resolve_platform_paths(
    platform: str = "all",
    custom_paths: Optional[List[str]] = None,
    include_workspace: bool = True,
) -> List[Path]:
    defaults = _get_default_platform_paths()
    targets = ["claude", "antigravity", "codex", "cursor"] if platform == "all" else [platform]
    resolved: List[Path] = []

    for p in targets:
        for dp in defaults.get(p, []):
            resolved.append(dp.resolve())

    if include_workspace and platform in ("all", "antigravity", "universal"):
        resolved.extend(_discover_workspace_skill_paths())

    if custom_paths:
        for extra in custom_paths:
            resolved.append(Path(os.path.expandvars(extra)).expanduser().resolve())

    seen: Set[Path] = set()
    deduped: List[Path] = []
    for path in resolved:
        if path not in seen:
            seen.add(path)
            deduped.append(path)
    return deduped


def _infer_execution_mode(meta: Dict[str, Any]) -> str:
    activation = str(meta.get("activation", "")).strip().lower()
    always_apply = meta.get("alwaysApply")
    if activation == "resident" or always_apply is True or str(always_apply).lower() == "true":
        return "resident"
    return "on_demand"


def _inspect_single_skill(dir_path: Path, platform: str) -> Optional[Dict[str, Any]]:
    skill_md = dir_path / "SKILL.md"
    has_skill_md = skill_md.is_file()
    has_scripts = (dir_path / "scripts").is_dir()
    has_references = (dir_path / "references").is_dir()
    if not (has_skill_md or has_scripts or has_references):
        return None

    meta: Dict[str, Any] = {}
    if has_skill_md:
        try:
            meta, _ = _parse_simple_frontmatter(skill_md)
        except PermissionError:
            sys.stderr.write(f"ACCESS_DENIED: {skill_md}\n")
        except Exception:
            meta = {}

    name = str(meta.get("name") or dir_path.name)
    description = str(meta.get("description") or "")
    resolved = dir_path.resolve()
    return {
        "id": dir_path.name,
        "name": name,
        "description": description,
        "platform": platform,
        "path": str(resolved),
        "has_skill_md": has_skill_md,
        "has_scripts": has_scripts,
        "has_references": has_references,
        "yaml_metadata": meta,
        "version_status": "UNTRACKED",
        "commit_sha": None,
        "upstream_url": None,
        "execution_mode": _infer_execution_mode(meta),
    }


def _scan_directory_tree(
    root_dir: Path,
    platform: str,
    max_depth: int,
    visited_realpaths: Set[str],
) -> Iterator[Dict[str, Any]]:
    try:
        real_root = str(root_dir.resolve())
        if real_root in visited_realpaths:
            sys.stderr.write(f"[WARN] Circular symlink detected at {root_dir}, skipping.\n")
            return
        visited_realpaths.add(real_root)
        if not root_dir.exists() or not root_dir.is_dir():
            return

        self_skill = _inspect_single_skill(root_dir, platform)
        if self_skill:
            yield self_skill
            return

        queue: List[Tuple[Path, int]] = [(root_dir, 1)]
        while queue:
            curr_dir, depth = queue.pop(0)
            if depth > max_depth:
                continue
            try:
                with os.scandir(curr_dir) as entries:
                    for entry in entries:
                        try:
                            if not entry.is_dir(follow_symlinks=True):
                                continue
                            if entry.name.startswith(".") or entry.name in ("__pycache__", "node_modules", "venv"):
                                continue
                            entry_path = Path(entry.path)
                            real_entry = str(entry_path.resolve())
                            if real_entry in visited_realpaths:
                                continue
                            visited_realpaths.add(real_entry)

                            skill = _inspect_single_skill(entry_path, platform)
                            if skill:
                                yield skill
                            elif depth < max_depth:
                                queue.append((entry_path, depth + 1))
                        except (PermissionError, FileNotFoundError):
                            continue
            except PermissionError:
                sys.stderr.write(f"ACCESS_DENIED: {curr_dir}\n")
            except FileNotFoundError:
                continue
    except PermissionError:
        sys.stderr.write(f"ACCESS_DENIED: {root_dir}\n")


def _scan_skills(
    platform: str = "all",
    custom_paths: Optional[List[str]] = None,
    max_depth: int = 3,
) -> Dict[str, Any]:
    target_paths = _resolve_platform_paths(platform=platform, custom_paths=custom_paths)
    found: List[Dict[str, Any]] = []
    visited: Set[str] = set()
    scanned_dirs = 0

    for path in target_paths:
        if not path.exists():
            sys.stderr.write(f"PATH_NOT_FOUND: {path}\n")
            continue
        scanned_dirs += 1
        inferred = platform
        if platform == "all":
            p_str = str(path).lower()
            if ".claude" in p_str:
                inferred = "claude"
            elif (
                ".gemini" in p_str
                or "antigravity" in p_str
                or any(part.lower() in WORKSPACE_AGENT_ROOTS for part in path.parts)
            ):
                inferred = "antigravity"
            elif "codex" in p_str or "copilot" in p_str:
                inferred = "codex"
            elif "cursor" in p_str:
                inferred = "cursor"
            else:
                inferred = "universal"

        for skill in _scan_directory_tree(path, inferred, max_depth, visited):
            found.append(skill)

    deduped: List[Dict[str, Any]] = []
    seen_paths: Set[str] = set()
    for s in found:
        if s["path"] not in seen_paths:
            seen_paths.add(s["path"])
            deduped.append(s)

    valid_count = sum(1 for s in deduped if s["has_skill_md"])
    return {
        "engine": ENGINE_TAG,
        "skills": deduped,
        "summary": {
            "total_scanned": scanned_dirs,
            "total_scanned_dirs": scanned_dirs,
            "valid_skills": valid_count,
            "invalid_skills": len(deduped) - valid_count,
        },
    }


def _strip_code_blocks(text: str) -> str:
    cleaned = re.sub(r"(?ms)^[ \t]*(```|~~~).*?(?:^\1[ \t]*$|\Z)", "", text)
    return re.sub(r"<!--.*?-->", "", cleaned, flags=re.DOTALL)


def _extract_headings(text: str) -> List[str]:
    clean = _strip_code_blocks(text)
    raw = re.findall(r"^[ \t]*#{1,3}[ \t]+(.+?)[ \t]*#*[ \t]*$", clean, flags=re.MULTILINE)
    out: List[str] = []
    for h in raw:
        t = re.sub(r"\*\*([^*]+)\*\*", r"\1", h)
        t = re.sub(r"\*([^*]+)\*", r"\1", t)
        t = re.sub(r"`([^`]+)`", r"\1", t)
        t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t).strip()
        if t:
            out.append(t)
    return out


def _is_section_matching(target_sec: str, existing_heading: str) -> bool:
    sec_norm = target_sec.strip().lower()
    head_norm = existing_heading.strip().lower()
    if head_norm == sec_norm:
        return True
    if re.search(r"\b(not|no|without|unrelated|anti)\b", head_norm):
        return False
    return bool(re.search(rf"\b{re.escape(sec_norm)}\b", head_norm))


def _parse_index_schema(index_path: Path) -> Dict[str, Any]:
    if not index_path.exists() or not index_path.is_file():
        raise FileNotFoundError(f"Index file not found: {index_path}")
    content = index_path.read_text(encoding="utf-8")
    if not content.strip():
        raise IndexSchemaError("INVALID_INDEX_SCHEMA: unable to parse section headers from index.md")
    headers = _extract_headings(content)
    if not headers:
        raise IndexSchemaError("INVALID_INDEX_SCHEMA: unable to parse section headers from index.md")

    req_secs: List[str] = []
    for h in headers:
        for target in ("When to Use", "Instructions", "Overview", "Examples", "References"):
            if target.lower() in h.lower() and target not in req_secs:
                req_secs.append(target)
    if not req_secs:
        req_secs = list(DEFAULT_REQUIRED_SECTIONS)
    return {
        "required_fields": list(DEFAULT_REQUIRED_FIELDS),
        "required_sections": req_secs,
        "recommended_dirs": list(DEFAULT_RECOMMENDED_DIRS),
    }


def _discover_parent_index(skill_dir: Path) -> Optional[Path]:
    resolved = skill_dir.resolve()
    for candidate_dir in (resolved.parent, resolved.parent.parent):
        cand = candidate_dir / "index.md"
        if cand.exists() and cand.is_file():
            return cand
    return None


def _audit_skill(skill_dir: Path, index_path: Optional[Path] = None) -> Dict[str, Any]:
    if not skill_dir.exists() or not skill_dir.is_dir():
        raise FileNotFoundError(f"Target skill directory not found: {skill_dir}")

    schema: Dict[str, Any] = {
        "required_fields": list(DEFAULT_REQUIRED_FIELDS),
        "required_sections": list(DEFAULT_REQUIRED_SECTIONS),
        "recommended_dirs": list(DEFAULT_RECOMMENDED_DIRS),
    }
    if index_path is not None:
        if index_path.exists():
            schema = _parse_index_schema(index_path)
    else:
        auto_idx = _discover_parent_index(skill_dir)
        if auto_idx is not None:
            try:
                schema = _parse_index_schema(auto_idx)
            except IndexSchemaError as exc:
                sys.stderr.write(f"[WARN] Ignoring invalid auto-discovered index.md at {auto_idx}: {exc}\n")

    entries = list(skill_dir.iterdir())
    if not entries:
        raise ValueError("TARGET_DIR_EMPTY: Directory contains no files.")

    missing_dirs = [d for d in schema["recommended_dirs"] if not (skill_dir / d).is_dir()]
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        missing_fields = list(schema["required_fields"])
        missing_sections = list(schema["required_sections"])
        proposed = [
            "---\n",
            f"name: {skill_dir.name}\n",
            f"description: Skill description for {skill_dir.name}\n",
            "---\n\n",
            f"# {skill_dir.name}\n\n",
        ] + [f"## {s}\n\nAdd details here.\n\n" for s in missing_sections]
        diff = "".join(
            difflib.unified_diff([], proposed, fromfile="SKILL.md (current)", tofile="SKILL.md (completed)")
        )
        return {
            "engine": ENGINE_TAG,
            "is_compliant": False,
            "missing_fields": missing_fields,
            "missing_sections": missing_sections,
            "missing_dirs": missing_dirs,
            "diff_content": diff,
            "details": {"has_skill_md": False},
        }

    meta, body = _parse_simple_frontmatter(skill_md)
    missing_fields = [f for f in schema["required_fields"] if f not in meta or not str(meta[f]).strip()]
    headings = _extract_headings(body)
    missing_sections = [
        sec for sec in schema["required_sections"] if not any(_is_section_matching(sec, eh) for eh in headings)
    ]
    is_compliant = not (missing_fields or missing_sections or missing_dirs)

    diff_text = ""
    if not is_compliant:
        orig_text = skill_md.read_text(encoding="utf-8", errors="replace")
        comp_lines = orig_text.splitlines(keepends=True)
        if comp_lines and not comp_lines[-1].endswith("\n"):
            comp_lines[-1] += "\n"
        for sec in missing_sections:
            comp_lines.append(f"\n## {sec}\n\nAdd details here.\n")
        diff_text = "".join(
            difflib.unified_diff(
                orig_text.splitlines(keepends=True),
                comp_lines,
                fromfile="SKILL.md (current)",
                tofile="SKILL.md (completed)",
            )
        )

    return {
        "engine": ENGINE_TAG,
        "is_compliant": is_compliant,
        "missing_fields": missing_fields,
        "missing_sections": missing_sections,
        "missing_dirs": missing_dirs,
        "diff_content": diff_text,
        "details": {"existing_fields": list(meta.keys())},
    }


def _find_default_workflow() -> Optional[Path]:
    base = Path.cwd().resolve()
    for cand in (base / "workflow.md", base / "WORKFLOW.md", base / ".agents" / "workflow.md", base / "docs" / "workflow.md"):
        if cand.is_file():
            return cand
    return None


def _parse_workflow_requirements(wf_path: Path) -> List[str]:
    if not wf_path.exists() or not wf_path.is_file():
        raise FileNotFoundError(f"ERR_WORKFLOW_NOT_FOUND: {wf_path}")
    size = wf_path.stat().st_size
    if size > MAX_WORKFLOW_FILE_SIZE:
        raise ValueError(f"WORKFLOW_FILE_TOO_LARGE: file size ({size} bytes) exceeds 5MB limit")
    if size == 0:
        return []
    content = wf_path.read_text(encoding="utf-8", errors="replace")

    required: List[str] = []
    seen: Set[str] = set()

    def add_skill(name: str) -> None:
        cleaned = name.strip().strip("`*\"'#()[]:").strip()
        if cleaned.endswith(".md"):
            cleaned = Path(cleaned).stem
        if "/" in cleaned or "\\" in cleaned:
            cleaned = Path(cleaned).name
            if cleaned.upper() == "SKILL":
                cleaned = Path(name).parent.name
        cleaned = cleaned.strip("`*\"'#()[]:").strip()
        if not re.match(r"^[a-zA-Z0-9_\-]+$", cleaned):
            return
        if cleaned.replace("-", "").replace("_", "").isdigit():
            return
        canon = SKILL_ALIASES.get(cleaned.lower(), cleaned)
        if canon and len(canon) >= 2 and canon not in seen:
            if canon.lower() not in ("skills", "skill", "plugins", "plugin", "skill.md", "http", "https"):
                seen.add(canon)
                required.append(canon)

    for m in re.findall(r"skills/([a-zA-Z0-9_\-]+)(?:/SKILL\.md|/)?", content, flags=re.IGNORECASE):
        add_skill(m)
    for line in re.findall(r"(?:綁定技能|調用技能|Global Meta Skills)[^:\n]*[：:]\s*([^\n\r]+)", content):
        for tok in re.split(r"[,;、\s]+", line):
            c = re.sub(r"\(.*?\)", "", tok).strip()
            if c:
                add_skill(c)
    for m1, m2 in re.findall(r"\|\s*\*\*([a-zA-Z0-9_\-]+)\*\*\s*\|\s*`?(?:skills/)?([a-zA-Z0-9_\-]+)", content):
        add_skill(m1)
        if m2 and m2 != m1:
            add_skill(m2)
    return required


def _workflow_audit(workflow_file: Optional[str], platform: str, custom_paths: Optional[List[str]]) -> Dict[str, Any]:
    target_wf = Path(workflow_file).resolve() if workflow_file else _find_default_workflow()
    if not target_wf:
        raise FileNotFoundError("ERR_WORKFLOW_NOT_FOUND: workflow.md not found in workspace")
    reqs = _parse_workflow_requirements(target_wf)
    scan_res = _scan_skills(platform=platform, custom_paths=custom_paths)
    local_map: Dict[str, Dict[str, Any]] = {}
    for s in scan_res["skills"]:
        local_map[s["name"].lower()] = s
        local_map[s["id"].lower()] = s

    items: List[Dict[str, Any]] = []
    installed_cnt = 0
    missing_cnt = 0
    incomplete_cnt = 0

    for name in reqs:
        lk = name.lower()
        canon_lk = SKILL_ALIASES.get(lk, lk)
        matched = local_map.get(lk) or local_map.get(canon_lk)
        if matched:
            sdir = Path(matched["path"])
            try:
                sub = _audit_skill(sdir)
                if sub["is_compliant"]:
                    status = "INSTALLED"
                    installed_cnt += 1
                    m_sec, m_dirs = [], []
                else:
                    status = "INCOMPLETE"
                    incomplete_cnt += 1
                    m_sec, m_dirs = sub["missing_sections"], sub["missing_dirs"]
            except Exception:
                status = "INSTALLED"
                installed_cnt += 1
                m_sec, m_dirs = [], []
            items.append(
                {
                    "name": name,
                    "status": status,
                    "installed_path": str(sdir),
                    "description": matched.get("description", ""),
                    "missing_sections": m_sec,
                    "missing_dirs": m_dirs,
                }
            )
        else:
            missing_cnt += 1
            items.append(
                {
                    "name": name,
                    "status": "MISSING",
                    "installed_path": None,
                    "missing_sections": [],
                    "missing_dirs": [],
                }
            )

    return {
        "engine": ENGINE_TAG,
        "workflow_path": str(target_wf),
        "total_required": len(reqs),
        "installed_count": installed_cnt,
        "missing_count": missing_cnt,
        "incomplete_count": incomplete_cnt,
        "is_fully_satisfied": bool(reqs and missing_cnt == 0 and incomplete_cnt == 0),
        "skills": items,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="skill-manager (fallback)", description="SkillManager stdlib fallback CLI")
    parser.add_argument("--version", "-v", action="store_true", help="Show version")
    subparsers = parser.add_subparsers(dest="command")

    p_hc = subparsers.add_parser("healthcheck", help="System health check")
    p_hc.add_argument("--format", "-f", default="json")

    p_scan = subparsers.add_parser("scan", help="Scan installed skills")
    p_scan.add_argument("--platform", "-p", default="all")
    p_scan.add_argument("--path", "--custom-paths", "--custom_paths", action="append", dest="paths")
    p_scan.add_argument("--depth", "-d", type=int, default=3)
    p_scan.add_argument("--format", "-f", default="table")
    p_scan.add_argument("--config", "-c", default=None)

    p_audit = subparsers.add_parser("audit", help="Audit skill structure")
    p_audit.add_argument("--target", "-t", required=True)
    p_audit.add_argument("--index", "-i", default=None)
    p_audit.add_argument("--format", "-f", default="table")

    p_wf = subparsers.add_parser("workflow-audit", help="Audit workflow requirements (read-only)")
    p_wf.add_argument("--workflow", "-w", default=None)
    p_wf.add_argument("--platform", "-p", default="all")
    p_wf.add_argument("--target-dir", "-t", default=None)
    p_wf.add_argument("--source", "-s", action="append", default=None)
    p_wf.add_argument("--auto-complete", "-a", action="store_true")
    p_wf.add_argument("--dry-run", action="store_true", default=True)
    p_wf.add_argument("--no-dry-run", action="store_false", dest="dry_run")
    p_wf.add_argument("--format", "-f", default="table")
    p_wf.add_argument("--config", "-c", default=None)

    for full_cmd in FULL_ENGINE_SUBCOMMANDS:
        subparsers.add_parser(full_cmd, help=f"Requires full engine: {full_cmd}")

    args, _unknown = parser.parse_known_args(argv)
    if args.version:
        sys.stdout.write(f"skill-manager v{VERSION} ({ENGINE_TAG})\n")
        return 0

    if not args.command:
        parser.print_help()
        return 0

    if args.command in FULL_ENGINE_SUBCOMMANDS:
        return _emit_full_engine_required(args.command)

    if args.command == "healthcheck":
        payload = {
            "status": "healthy",
            "code": 200,
            "version": VERSION,
            "python": sys.version.split()[0],
            "engine": ENGINE_TAG,
        }
        if args.format.lower() == "json":
            _emit_json(payload)
        else:
            sys.stdout.write(f"HEALTHY (200) - skill-manager v{VERSION} [{ENGINE_TAG}]\n")
        return 0

    if args.command == "scan":
        plat = args.platform.lower()
        if plat not in ("claude", "antigravity", "codex", "cursor", "universal", "all"):
            sys.stderr.write(f"VALIDATION_ERROR: Invalid platform '{args.platform}'.\n")
            return 2
        if args.depth < 1 or args.depth > 5:
            sys.stderr.write("VALIDATION_ERROR: --depth must be between 1 and 5.\n")
            return 2
        res = _scan_skills(platform=plat, custom_paths=args.paths, max_depth=args.depth)
        if args.format.lower() == "json":
            _emit_json(res)
        else:
            for s in res["skills"]:
                sys.stdout.write(f"{s['name']}\t{s['platform']}\t{s['execution_mode']}\t{s['path']}\n")
            sys.stdout.write(f"Total skills found: {res['summary']['valid_skills']}\n")
        return 0

    if args.command == "audit":
        target_p = Path(args.target).resolve()
        idx_p = Path(args.index).resolve() if args.index else None
        try:
            res = _audit_skill(target_p, index_path=idx_p)
        except FileNotFoundError as fnf:
            sys.stderr.write(f"ERR_PATH_NOT_FOUND: {fnf}\n")
            return 2
        except ValueError as ve:
            sys.stderr.write(f"{ve}\n")
            return 2
        except IndexSchemaError as ise:
            sys.stderr.write(f"{ise}\n")
            return 3
        except PermissionError as pe:
            sys.stderr.write(f"ACCESS_DENIED: {pe}\n")
            return 5

        if args.format.lower() == "json":
            _emit_json(res)
        else:
            sys.stdout.write(f"Audit Status: {'COMPLIANT' if res['is_compliant'] else 'NON-COMPLIANT'}\n")
        return 0

    if args.command == "workflow-audit":
        if args.auto_complete:
            return _emit_full_engine_required("workflow-audit --auto-complete")
        plat = args.platform.lower()
        if plat not in ("claude", "antigravity", "codex", "cursor", "universal", "all"):
            sys.stderr.write(f"VALIDATION_ERROR: Invalid platform '{args.platform}'.\n")
            return 2
        c_paths = [str(Path(args.target_dir).resolve())] if args.target_dir else None
        try:
            res = _workflow_audit(args.workflow, platform=plat, custom_paths=c_paths)
        except FileNotFoundError as fnf:
            sys.stderr.write(f"ERR_WORKFLOW_NOT_FOUND: {fnf}\n")
            return 2
        except ValueError as ve:
            sys.stderr.write(f"{ve}\n")
            return 2
        except PermissionError as pe:
            sys.stderr.write(f"ACCESS_DENIED: {pe}\n")
            return 5

        if args.format.lower() == "json":
            _emit_json(res)
        else:
            sys.stdout.write(
                f"Workflow Skills Audit: total={res['total_required']} installed={res['installed_count']} "
                f"incomplete={res['incomplete_count']} missing={res['missing_count']}\n"
            )
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
