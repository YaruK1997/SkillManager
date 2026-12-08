"""Workflow profile configuration model and TOML loader (FR-21)."""

from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

MAX_WORKFLOW_PROFILE_SIZE = 1 * 1024 * 1024  # 1,048,576 bytes (1 MB)

DEFAULT_WORKFLOW_CANDIDATES: List[str] = [
    "workflow.md",
    "WORKFLOW.md",
    ".agents/workflow.md",
    "docs/workflow.md",
    ".workflow/Workflow-for-Agent/multi_agent_workflow.md",
    ".workflow/Workflow-for-Agent/workflow.md",
    "Workflow-for-Agent/multi_agent_workflow.md",
    "Workflow-for-Agent/workflow.md",
]

DEFAULT_SKILL_ALIASES: Dict[str, str] = {
    "tdd": "test-driven-development",
    "pwg": "PWG",
}

DEFAULT_STRIP_CHARS = "`*\"'#()[]:：、，。；！？（）【】「」『』《》〈〉"

DEFAULT_BINDING_KEYWORDS: List[str] = [
    "綁定技能",
    "調用技能",
    "Global Meta Skills",
    "綁定",
]

DEFAULT_IGNORE_WORDS: List[str] = [
    "skills",
    "skill",
    "plugins",
    "plugin",
    "skill.md",
    "http",
    "https",
]

DEFAULT_PERSONAL_PROFILE_REL_PATH = Path("distributions") / "personal" / "profiles" / "multi_agent_workflow.toml"


@dataclass
class WorkflowProfile:
    """Extraction and detection profile for workflow skill auditing."""

    name: str = "default"
    version: str = "1.0"
    default_candidates: List[str] = field(default_factory=lambda: list(DEFAULT_WORKFLOW_CANDIDATES))
    aliases: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SKILL_ALIASES))
    strip_chars: str = DEFAULT_STRIP_CHARS
    binding_keywords: List[str] = field(default_factory=lambda: list(DEFAULT_BINDING_KEYWORDS))
    extract_backticks_in_binding: bool = True
    extract_multiline_tables: bool = True
    extract_tree_global_meta: bool = True
    ignore_words: List[str] = field(default_factory=lambda: list(DEFAULT_IGNORE_WORDS))


def _validate_candidate_path(candidate: str) -> str:
    """Validate that a relative workflow candidate path cannot escape workspace (CWE-22)."""
    if not isinstance(candidate, str) or not candidate.strip():
        raise ValueError("INVALID_WORKFLOW_PROFILE: default_candidates entries must be non-empty strings")

    normalized = candidate.strip()
    if normalized.startswith(("/", "\\")) or (len(normalized) >= 2 and normalized[1] == ":"):
        raise ValueError(f"INVALID_WORKFLOW_PROFILE: absolute candidate path '{candidate}' is forbidden")

    posix_parts = normalized.replace("\\", "/").split("/")
    if ".." in posix_parts or Path(normalized).is_absolute():
        raise ValueError(f"INVALID_WORKFLOW_PROFILE: path traversal in candidate '{candidate}' is forbidden")

    return normalized


def _validate_str_list(value: Any, field_name: str) -> List[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"INVALID_WORKFLOW_PROFILE: '{field_name}' must be a list of strings")
    return [item for item in value]


def _parse_profile_data(data: Dict[str, Any]) -> WorkflowProfile:
    """Validate TOML dictionary and construct a WorkflowProfile."""
    if not isinstance(data, dict):
        raise ValueError("INVALID_WORKFLOW_PROFILE: root TOML document must be a table")

    profile_sec = data.get("profile", {})
    if not isinstance(profile_sec, dict):
        raise ValueError("INVALID_WORKFLOW_PROFILE: '[profile]' must be a table")

    name = profile_sec.get("name", "default")
    version = profile_sec.get("version", "1.0")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("INVALID_WORKFLOW_PROFILE: 'profile.name' must be a non-empty string")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("INVALID_WORKFLOW_PROFILE: 'profile.version' must be a non-empty string")

    detection_sec = data.get("detection", {})
    if not isinstance(detection_sec, dict):
        raise ValueError("INVALID_WORKFLOW_PROFILE: '[detection]' must be a table")

    if "default_candidates" in detection_sec:
        raw_candidates = _validate_str_list(detection_sec["default_candidates"], "detection.default_candidates")
        candidates = [_validate_candidate_path(c) for c in raw_candidates]
    else:
        candidates = list(DEFAULT_WORKFLOW_CANDIDATES)

    aliases_sec = data.get("aliases", {})
    if not isinstance(aliases_sec, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in aliases_sec.items()
    ):
        raise ValueError("INVALID_WORKFLOW_PROFILE: '[aliases]' must map strings to strings")
    aliases = {k.lower(): v for k, v in aliases_sec.items()} if aliases_sec else dict(DEFAULT_SKILL_ALIASES)

    extraction_sec = data.get("extraction", {})
    if not isinstance(extraction_sec, dict):
        raise ValueError("INVALID_WORKFLOW_PROFILE: '[extraction]' must be a table")

    strip_chars = extraction_sec.get("strip_chars", DEFAULT_STRIP_CHARS)
    if not isinstance(strip_chars, str):
        raise ValueError("INVALID_WORKFLOW_PROFILE: 'extraction.strip_chars' must be a string")

    binding_keywords = (
        _validate_str_list(extraction_sec["binding_keywords"], "extraction.binding_keywords")
        if "binding_keywords" in extraction_sec
        else list(DEFAULT_BINDING_KEYWORDS)
    )

    ignore_words = (
        _validate_str_list(extraction_sec["ignore_words"], "extraction.ignore_words")
        if "ignore_words" in extraction_sec
        else list(DEFAULT_IGNORE_WORDS)
    )

    def _get_bool(key: str, default: bool) -> bool:
        val = extraction_sec.get(key, default)
        if not isinstance(val, bool):
            raise ValueError(f"INVALID_WORKFLOW_PROFILE: 'extraction.{key}' must be a boolean")
        return val

    return WorkflowProfile(
        name=name.strip(),
        version=version.strip(),
        default_candidates=candidates,
        aliases=aliases,
        strip_chars=strip_chars,
        binding_keywords=binding_keywords,
        extract_backticks_in_binding=_get_bool("extract_backticks_in_binding", True),
        extract_multiline_tables=_get_bool("extract_multiline_tables", True),
        extract_tree_global_meta=_get_bool("extract_tree_global_meta", True),
        ignore_words=ignore_words,
    )


def _load_explicit_profile(path: Path) -> WorkflowProfile:
    """Load and strictly validate an explicit TOML profile file."""
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"ERR_WORKFLOW_PROFILE_NOT_FOUND: {path}")

    size = path.stat().st_size
    if size > MAX_WORKFLOW_PROFILE_SIZE:
        raise ValueError(
            f"WORKFLOW_PROFILE_TOO_LARGE: profile size ({size} bytes) exceeds 1MB limit"
        )

    try:
        raw_text = path.read_text(encoding="utf-8")
        data = tomllib.loads(raw_text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"INVALID_WORKFLOW_PROFILE: TOML syntax error: {exc}") from exc
    except OSError as exc:
        raise ValueError(f"INVALID_WORKFLOW_PROFILE: cannot read profile: {exc}") from exc

    return _parse_profile_data(data)


def load_workflow_profile(
    profile_path: Optional[Path | str] = None,
    start_dir: Optional[Path] = None,
) -> WorkflowProfile:
    """Load workflow extraction profile from explicit path or workspace default.

    When profile_path is None, checks `<start_dir or cwd>/distributions/personal/profiles/multi_agent_workflow.toml`.
    If the auto-discovered file is corrupt, logs a warning to stderr and falls back to built-in defaults.
    """
    if profile_path is not None:
        return _load_explicit_profile(Path(profile_path))

    base = (start_dir or Path.cwd()).resolve()
    auto_path = base / DEFAULT_PERSONAL_PROFILE_REL_PATH
    if auto_path.exists() and auto_path.is_file():
        try:
            return _load_explicit_profile(auto_path)
        except Exception as exc:
            sys.stderr.write(f"[WARN] Ignoring invalid auto-discovered workflow profile at {auto_path}: {exc}\n")

    return WorkflowProfile()
