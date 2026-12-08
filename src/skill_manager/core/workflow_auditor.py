"""Workflow specification parser, skill requirement auditor, and startup auto-completer."""

import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from skill_manager.config import AppConfig
from skill_manager.core.indexer import audit_skill, complete_skill
from skill_manager.core.scanner import scan_skills
from skill_manager.core.workflow_profile import (
    DEFAULT_SKILL_ALIASES,
    WorkflowProfile,
    load_workflow_profile,
)
from skill_manager.models import (
    PlatformType,
    WorkflowAuditResult,
    WorkflowCompleteResult,
    WorkflowSkillRequirement,
    WorkflowSkillStatus,
)

# Backward-compatible constant re-exports
SKILL_ALIASES = dict(DEFAULT_SKILL_ALIASES)

MAX_WORKFLOW_FILE_SIZE = 5 * 1024 * 1024  # 5,242,880 bytes (5 MB)

_NON_SKILL_EXT_RE = re.compile(
    r"\.(?:py|json|ya?ml|toml|sh|log|txt|csv|html?|css|js|ts|md)$",
    re.IGNORECASE,
)
_SPEC_OR_TASK_ID_RE = re.compile(
    r"^(?:AC|EC|FR|NFR|CP|T-S\d|DEF|REV|V\d)-",
    re.IGNORECASE,
)
_PATH_REF_RE = re.compile(
    r"(?<!\.\./)(?:plugins/[a-zA-Z0-9_\-]+/)?skills/([a-zA-Z0-9_\-]+)(?:/[a-zA-Z0-9_\-]+\.md|/)?",
    re.IGNORECASE,
)
_TABLE_BOLD_RE = re.compile(
    r"\|\s*\*\*([a-zA-Z0-9_\-]+)\*\*\s*\|\s*`?(?:skills/)?([a-zA-Z0-9_\-]+)"
)
_TREE_META_RE = re.compile(r"[├└]──\s*`?([a-zA-Z0-9_\-]+)`?(?:\s|$|[（(])")
_BACKTICK_TOKEN_RE = re.compile(r"`([a-zA-Z0-9_\-]+)`")


class WorkflowAuditError(Exception):
    """Base exception for workflow audit operations."""
    pass


def find_default_workflow_file(
    start_dir: Optional[Path] = None,
    profile: Optional[WorkflowProfile] = None,
) -> Optional[Path]:
    """Auto-detect workflow specification file in current workspace with CWE-22 containment."""
    base = (start_dir or Path.cwd()).resolve()
    prof = profile or load_workflow_profile(start_dir=base)

    for rel_candidate in prof.default_candidates:
        if not isinstance(rel_candidate, str) or not rel_candidate.strip():
            continue
        norm = rel_candidate.strip()
        if norm.startswith(("/", "\\")) or ".." in norm.replace("\\", "/").split("/"):
            continue
        candidate = (base / norm).resolve()
        if not candidate.is_relative_to(base):
            continue
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def _build_keyword_binding_re(keywords: List[str]) -> Optional[re.Pattern[str]]:
    """Build regex matching explicit keyword + colon bindings (e.g. 綁定技能：..., 綁定：...)."""
    escaped = [re.escape(k) for k in keywords if k and k != "綁定"]
    if "綁定" in keywords or not escaped:
        # '綁定' requires a colon unless handled by backtick-only binding matcher
        parts = escaped + [r"綁定"]
    else:
        parts = escaped
    alt = "|".join(parts)
    return re.compile(rf"(?:{alt})[^:\n\r|]*?[：:]\s*([^\n\r|]+)")


def _build_bare_backtick_binding_re() -> re.Pattern[str]:
    """Match colon-less '綁定' ONLY when followed directly by backticked skill identifiers."""
    return re.compile(r"綁定\s+((?:`[a-zA-Z0-9_\-]+`(?:\s*[,;、，\s]\s*)?)+)")


def parse_workflow_requirements(
    workflow_path: Path,
    profile: Optional[WorkflowProfile] = None,
) -> List[str]:
    """Parse workflow.md / multi_agent_workflow.md to extract required skill names.

    Raises:
        FileNotFoundError: If workflow file does not exist.
        ValueError: If file exceeds 5MB limit.
    """
    wf_path = Path(workflow_path)
    if not wf_path.exists() or not wf_path.is_file():
        raise FileNotFoundError(f"ERR_WORKFLOW_NOT_FOUND: {wf_path}")

    # Check file size (EC-06-02 / EC-23)
    file_size = wf_path.stat().st_size
    if file_size > MAX_WORKFLOW_FILE_SIZE:
        raise ValueError(f"WORKFLOW_FILE_TOO_LARGE: file size ({file_size} bytes) exceeds 5MB limit")

    if file_size == 0:
        return []

    try:
        content = wf_path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        sys.stderr.write(f"[WARN] Error reading workflow file: {e}\n")
        return []

    prof = profile or load_workflow_profile()
    aliases = {k.lower(): v for k, v in prof.aliases.items()}
    ignore_words = {w.lower() for w in prof.ignore_words}
    strip_chars = prof.strip_chars + " \t\r\n"

    required_skills: List[str] = []
    seen: Set[str] = set()

    def add_skill(raw_name: str, from_path: bool = False) -> None:
        raw = raw_name.strip()
        if not raw:
            return
        # CWE-22: reject path traversal or absolute paths before stripping segments
        raw_unquoted = raw.lstrip("`*\"' ")
        if ".." in raw or raw_unquoted.startswith(("/", "\\")):
            return

        cleaned = raw.strip(strip_chars)
        if not from_path:
            if "/" in cleaned or "\\" in cleaned:
                # Only permit explicit skills/<name>/... relative refs if passed directly
                m_rel = _PATH_REF_RE.search(cleaned)
                if not m_rel:
                    return
                cleaned = m_rel.group(1)
            elif _NON_SKILL_EXT_RE.search(cleaned):
                return

        cleaned = cleaned.strip(strip_chars)
        if not re.match(r"^[a-zA-Z0-9_\-]+$", cleaned):
            return
        if cleaned.replace("-", "").replace("_", "").isdigit():
            return
        if _SPEC_OR_TASK_ID_RE.match(cleaned):
            return

        canon = aliases.get(cleaned.lower(), cleaned)
        if canon and len(canon) >= 2 and canon not in seen:
            if canon.lower() not in ignore_words:
                seen.add(canon)
                required_skills.append(canon)

    # Pattern 1: Path references like `skills/<skill-name>/SKILL.md`, `skills/PWG/core-governance.md`, `plugins/*/skills/<name>/`
    for m in _PATH_REF_RE.finditer(content):
        add_skill(m.group(1), from_path=True)

    # Pattern 2: Keyword + colon bindings, `<br>` cells, colon-less backtick bindings, and multiline tables
    colon_binding_re = _build_keyword_binding_re(prof.binding_keywords)
    bare_backtick_re = _build_bare_backtick_binding_re()
    split_re = re.compile(r"[,;、，。；\s]+")

    def extract_tokens_from_fragment(fragment: str) -> None:
        # Remove inline parenthetical notes like (Skills Allocation) or （...） unless they contain backticks
        if prof.extract_backticks_in_binding:
            for bt in _BACKTICK_TOKEN_RE.findall(fragment):
                add_skill(bt)
        cleaned_frag = re.sub(r"\([^)]*\)|（[^）]*）", " ", fragment)
        for tok in split_re.split(cleaned_frag):
            if tok:
                add_skill(tok)

    def ends_with_continuation(text: str) -> bool:
        stripped = text.rstrip(" \t|")
        return stripped.endswith(",") or stripped.endswith("、") or stripped.endswith("，")

    in_multiline_binding = False
    for raw_line in content.splitlines():
        line_matched_binding = False
        # Split `<br>` tags inside table rows so each logical segment is parsed cleanly
        segments = re.split(r"<br\s*/?>", raw_line, flags=re.IGNORECASE)
        for seg in segments:
            if colon_binding_re:
                for m in colon_binding_re.finditer(seg):
                    line_matched_binding = True
                    frag = m.group(1)
                    extract_tokens_from_fragment(frag)
                    if prof.extract_multiline_tables and ends_with_continuation(frag):
                        in_multiline_binding = True

            if prof.extract_backticks_in_binding:
                for m in bare_backtick_re.finditer(seg):
                    line_matched_binding = True
                    for bt in _BACKTICK_TOKEN_RE.findall(m.group(1)):
                        add_skill(bt)

        if prof.extract_multiline_tables and in_multiline_binding and not line_matched_binding:
            stripped_line = raw_line.strip()
            if not stripped_line or re.match(r"^\|[\s:\-|]+\|$", stripped_line):
                in_multiline_binding = False
            else:
                # Inspect table columns (or full line if non-table) that contain skill identifiers
                cells = [c.strip() for c in raw_line.split("|")] if "|" in raw_line else [raw_line]
                cont_found = False
                for cell in cells:
                    if not cell:
                        continue
                    # Only treat a continuation cell as binding continuation if it doesn't start a new prose field
                    if re.match(r"^[a-zA-Z0-9_`\-,\s、，]+$", cell):
                        extract_tokens_from_fragment(cell)
                        if ends_with_continuation(cell):
                            cont_found = True
                in_multiline_binding = cont_found

    # Pattern 3: Table items matching `| **skill-name** | skills/skill-name/... |`
    for m1, m2 in _TABLE_BOLD_RE.findall(content):
        add_skill(m1)
        if m2 and m2 != m1:
            add_skill(m2)

    # Pattern 4: Global Meta ASCII tree entries (`├── using-superpowers (...)`)
    if prof.extract_tree_global_meta:
        for m in _TREE_META_RE.finditer(content):
            add_skill(m.group(1))

    return required_skills


def find_skill_in_sources(skill_name: str, source_dirs: List[Path]) -> Optional[Path]:
    """Search for an existing skill directory within candidate source directories."""
    canon_name = SKILL_ALIASES.get(skill_name.lower(), skill_name)

    for src in source_dirs:
        if not src.exists() or not src.is_dir():
            continue

        direct = src / canon_name
        if direct.exists() and direct.is_dir():
            return direct

        direct_raw = src / skill_name
        if direct_raw.exists() and direct_raw.is_dir():
            return direct_raw

        try:
            for entry in src.iterdir():
                if entry.is_dir():
                    if entry.name.lower() in (canon_name.lower(), skill_name.lower()):
                        return entry
                    sub_match = entry / canon_name
                    if sub_match.exists() and sub_match.is_dir():
                        return sub_match
        except PermissionError:
            continue

    return None


def audit_workflow_skills(
    workflow_path: Optional[Path | str] = None,
    platform: PlatformType = PlatformType.ALL,
    custom_paths: Optional[List[str]] = None,
    config: Optional[AppConfig] = None,
    profile_path: Optional[Path | str] = None,
    profile: Optional[WorkflowProfile] = None,
) -> WorkflowAuditResult:
    """Audit local skills against workflow specifications.

    Raises:
        FileNotFoundError: If workflow file or explicit profile cannot be located.
        ValueError: If workflow file or profile is invalid / too large.
    """
    prof = profile if profile is not None else load_workflow_profile(profile_path=profile_path)
    aliases = {k.lower(): v for k, v in prof.aliases.items()}

    target_workflow = Path(workflow_path) if workflow_path is not None else None
    if not target_workflow:
        target_workflow = find_default_workflow_file(profile=prof)
        if not target_workflow:
            raise FileNotFoundError("ERR_WORKFLOW_NOT_FOUND: workflow.md not found in workspace")

    target_workflow = target_workflow.resolve()
    required_skill_names = parse_workflow_requirements(target_workflow, profile=prof)

    # Scan local skills
    scan_res = scan_skills(platform=platform, custom_paths=custom_paths, config=config)

    # Build local lookup map (by name and id)
    local_skills_map: Dict[str, Any] = {}
    for s in scan_res.skills:
        local_skills_map[s.name.lower()] = s
        local_skills_map[s.id.lower()] = s

    audit_items: List[WorkflowSkillRequirement] = []
    installed_count = 0
    missing_count = 0
    incomplete_count = 0

    for name in required_skill_names:
        lookup_key = name.lower()
        canon_lookup = aliases.get(lookup_key, lookup_key).lower()

        matched_entity = local_skills_map.get(lookup_key) or local_skills_map.get(canon_lookup)

        if matched_entity:
            skill_dir = Path(matched_entity.path)
            try:
                sub_audit = audit_skill(skill_dir)
                if sub_audit.is_compliant:
                    status = WorkflowSkillStatus.INSTALLED
                    installed_count += 1
                    missing_secs = []
                    missing_dirs = []
                else:
                    status = WorkflowSkillStatus.INCOMPLETE
                    incomplete_count += 1
                    missing_secs = sub_audit.missing_sections
                    missing_dirs = sub_audit.missing_dirs
            except Exception:
                status = WorkflowSkillStatus.INSTALLED
                installed_count += 1
                missing_secs = []
                missing_dirs = []

            audit_items.append(
                WorkflowSkillRequirement(
                    name=name,
                    status=status,
                    installed_path=str(skill_dir),
                    description=matched_entity.description or "",
                    missing_sections=missing_secs,
                    missing_dirs=missing_dirs,
                )
            )
        else:
            status = WorkflowSkillStatus.MISSING
            missing_count += 1
            audit_items.append(
                WorkflowSkillRequirement(
                    name=name,
                    status=status,
                    installed_path=None,
                    missing_sections=[],
                    missing_dirs=[],
                )
            )

    is_satisfied = (len(required_skill_names) > 0 and missing_count == 0 and incomplete_count == 0)

    return WorkflowAuditResult(
        workflow_path=str(target_workflow),
        total_required=len(required_skill_names),
        installed_count=installed_count,
        missing_count=missing_count,
        incomplete_count=incomplete_count,
        is_fully_satisfied=is_satisfied,
        skills=audit_items,
    )


def complete_workflow_skills(
    audit_result: WorkflowAuditResult,
    target_dir: Optional[Path] = None,
    skill_sources: Optional[List[Path]] = None,
    dry_run: bool = True,
    selected_skills: Optional[List[str]] = None,
) -> WorkflowCompleteResult:
    """Auto-complete missing or incomplete workflow skills (optionally filtered by selected_skills).

    If source skill directory is found in skill_sources, copy it.
    Otherwise, generate standard compliant SKILL.md skeleton and directories.
    """
    selected_filter: Optional[Set[str]] = None
    if selected_skills is not None:
        selected_filter = set()
        for s in selected_skills:
            if s and s.strip():
                low = s.strip().lower()
                selected_filter.add(low)
                selected_filter.add(SKILL_ALIASES.get(low, low).lower())
        if not selected_filter:
            return WorkflowCompleteResult(
                success=True,
                dry_run=dry_run,
                completed_skills=[],
                created_skeletons=[],
                modified_files=[],
                diff_summary=None,
            )

    dest_dir = target_dir
    if not dest_dir:
        dest_dir = Path.cwd() / ".agents" / "skills"
    dest_dir = dest_dir.resolve()

    candidate_sources: List[Path] = list(skill_sources or [])
    default_sources = [
        Path.cwd() / "skill-packs",
        Path.cwd() / "skills",
        dest_dir,
    ]
    for d in default_sources:
        if d.exists() and d not in candidate_sources:
            candidate_sources.append(d)

    completed_skills: List[str] = []
    created_skeletons: List[str] = []
    modified_files: List[str] = []
    diff_snippets: List[str] = []

    for req in audit_result.skills:
        if req.status == WorkflowSkillStatus.INSTALLED:
            continue

        skill_name = req.name
        if selected_filter is not None and skill_name.lower() not in selected_filter:
            continue

        if req.status == WorkflowSkillStatus.MISSING:
            found_src = find_skill_in_sources(skill_name, candidate_sources)

            target_skill_path = dest_dir / skill_name
            if found_src and found_src.resolve() != target_skill_path.resolve():
                diff_snippets.append(f"--- [COPY] {skill_name}\n+++ from {found_src} -> {target_skill_path}\n")
                if not dry_run:
                    try:
                        dest_dir.mkdir(parents=True, exist_ok=True)
                        shutil.copytree(found_src, target_skill_path, dirs_exist_ok=True)
                        modified_files.append(str(target_skill_path))
                        completed_skills.append(skill_name)
                    except PermissionError as pe:
                        raise PermissionError(f"WRITE_PERMISSION_DENIED: {target_skill_path}") from pe
                else:
                    completed_skills.append(skill_name)
                    modified_files.append(str(target_skill_path))
            else:
                diff_snippets.append(f"--- [SKELETON] {skill_name}\n+++ create {target_skill_path}/SKILL.md\n")
                if not dry_run:
                    try:
                        dest_dir.mkdir(parents=True, exist_ok=True)
                        target_skill_path.mkdir(parents=True, exist_ok=True)
                        skill_md = target_skill_path / "SKILL.md"
                        initial_content = (
                            f"---\nname: {skill_name}\ndescription: Auto-generated skill for {skill_name}\n---\n\n"
                            f"# {skill_name}\n\n"
                        )
                        skill_md.write_text(initial_content, encoding="utf-8")
                        ok, diff_t, mods = complete_skill(target_skill_path, dry_run=False)
                        if ok:
                            created_skeletons.append(skill_name)
                            completed_skills.append(skill_name)
                            if str(skill_md) not in mods:
                                mods.append(str(skill_md))
                            modified_files.extend(mods)
                            if diff_t:
                                diff_snippets.append(diff_t)
                    except PermissionError as pe:
                        raise PermissionError(f"WRITE_PERMISSION_DENIED: {target_skill_path}") from pe
                else:
                    created_skeletons.append(skill_name)
                    completed_skills.append(skill_name)
                    modified_files.append(str(target_skill_path / "SKILL.md"))

        elif req.status == WorkflowSkillStatus.INCOMPLETE and req.installed_path:
            skill_path = Path(req.installed_path)
            diff_snippets.append(f"--- [COMPLETE] {skill_name} at {skill_path}\n")
            if not dry_run:
                try:
                    ok, diff_t, mods = complete_skill(skill_path, dry_run=False)
                    if ok:
                        completed_skills.append(skill_name)
                        modified_files.extend(mods)
                        if diff_t:
                            diff_snippets.append(diff_t)
                except PermissionError as pe:
                    raise PermissionError(f"WRITE_PERMISSION_DENIED: {skill_path}") from pe
            else:
                ok, diff_t, mods = complete_skill(skill_path, dry_run=True)
                completed_skills.append(skill_name)
                modified_files.extend(mods)
                if diff_t:
                    diff_snippets.append(diff_t)

    diff_summary = "".join(diff_snippets) if diff_snippets else None

    return WorkflowCompleteResult(
        success=True,
        dry_run=dry_run,
        completed_skills=completed_skills,
        created_skeletons=created_skeletons,
        modified_files=modified_files,
        diff_summary=diff_summary,
    )
