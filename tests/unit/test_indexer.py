"""Unit tests for indexer and audit module (FR-03)."""

from pathlib import Path
import pytest
from skill_manager.core.indexer import (
    IndexSchemaError,
    audit_skill,
    complete_skill,
    parse_index_schema,
)


@pytest.mark.r1
def test_t_r1_ac_03_01_audit_incomplete_skill(sample_incomplete_skill, sample_index_file):
    """T-R1-AC-03-01 (Source: AC-03-01): Incomplete skill fails audit and identifies missing sections & dirs."""
    res = audit_skill(sample_incomplete_skill, index_path=sample_index_file)
    assert res.is_compliant is False
    assert "When to Use" in res.missing_sections
    assert "Instructions" in res.missing_sections
    assert "scripts" in res.missing_dirs
    assert "references" in res.missing_dirs
    assert res.diff_content is not None
    assert "## When to Use" in res.diff_content


@pytest.mark.r1
def test_t_r1_ac_03_02_complete_skill_applied(sample_incomplete_skill, sample_index_file):
    """T-R1-AC-03-02 (Source: AC-03-02): Auto-completion fixes missing sections and creates directories."""
    # Run completion with dry_run=False
    success, diff, modified = complete_skill(sample_incomplete_skill, index_path=sample_index_file, dry_run=False)
    assert success is True
    assert len(modified) > 0

    # Verify directories exist
    assert (sample_incomplete_skill / "scripts").is_dir()
    assert (sample_incomplete_skill / "references").is_dir()

    # Verify SKILL.md now contains missing sections
    skill_md = sample_incomplete_skill / "SKILL.md"
    content = skill_md.read_text(encoding="utf-8")
    assert "## When to Use" in content
    assert "## Instructions" in content

    # Re-audit should now be compliant
    re_audit = audit_skill(sample_incomplete_skill, index_path=sample_index_file)
    assert re_audit.is_compliant is True


@pytest.mark.r2
def test_t_r2_ac_03_03_invalid_index_schema(temp_dir):
    """T-R2-AC-03-03 (Source: AC-03-03): Empty index.md raises IndexSchemaError."""
    bad_index = temp_dir / "bad_index.md"
    bad_index.write_text("   \n\n  ", encoding="utf-8")

    with pytest.raises(IndexSchemaError, match="INVALID_INDEX_SCHEMA"):
        parse_index_schema(bad_index)


@pytest.mark.r2
def test_t_r2_ec_03_01_empty_directory_audit(temp_dir):
    """T-R2-EC-03-01 (Source: EC-03-01): Empty target directory raises ValueError."""
    empty_skill = temp_dir / "empty-skill-dir"
    empty_skill.mkdir()

    with pytest.raises(ValueError, match="TARGET_DIR_EMPTY"):
        audit_skill(empty_skill)


@pytest.mark.r1
def test_audit_fully_compliant_skill(sample_valid_skill, sample_index_file):
    """T-R1-AC-03-01 (Source: AC-03-01): Audit of valid skill returns compliant."""
    res = audit_skill(sample_valid_skill, index_path=sample_index_file)
    assert res.is_compliant is True
    assert len(res.missing_fields) == 0
    assert len(res.missing_sections) == 0
    assert len(res.missing_dirs) == 0


@pytest.mark.r1
def test_complete_skill_missing_frontmatter(temp_dir):
    """Verify Frontmatter completion for existing SKILL.md missing description or entire frontmatter."""
    # Case 1: SKILL.md with frontmatter but missing description
    skill1 = temp_dir / "skill-missing-desc"
    skill1.mkdir()
    skill1_md = skill1 / "SKILL.md"
    skill1_md.write_text("---\nname: skill-missing-desc\n---\n# skill-missing-desc\n## When to Use\nDetails\n## Instructions\nSteps\n", encoding="utf-8")
    (skill1 / "scripts").mkdir()
    (skill1 / "references").mkdir()

    res1 = audit_skill(skill1)
    assert "description" in res1.missing_fields

    success, diff, modified = complete_skill(skill1, dry_run=False)
    assert success is True
    assert str(skill1_md) in modified

    content1 = skill1_md.read_text(encoding="utf-8")
    assert "description: Skill description for skill-missing-desc" in content1
    re_audit1 = audit_skill(skill1)
    assert re_audit1.is_compliant is True

    # Case 2: SKILL.md without any frontmatter
    skill2 = temp_dir / "skill-no-fm"
    skill2.mkdir()
    skill2_md = skill2 / "SKILL.md"
    skill2_md.write_text("# skill-no-fm\n## When to Use\nDetails\n## Instructions\nSteps\n", encoding="utf-8")
    (skill2 / "scripts").mkdir()
    (skill2 / "references").mkdir()

    res2 = audit_skill(skill2)
    assert "name" in res2.missing_fields
    assert "description" in res2.missing_fields

    success2, diff2, modified2 = complete_skill(skill2, dry_run=False)
    assert success2 is True
    content2 = skill2_md.read_text(encoding="utf-8")
    assert content2.startswith("---\nname: skill-no-fm\ndescription: Skill description for skill-no-fm\n---\n")
    re_audit2 = audit_skill(skill2)
    assert re_audit2.is_compliant is True


@pytest.mark.r1
def test_audit_skill_code_block_false_positive(temp_dir):
    """Verify code block comments are stripped to prevent false positives in heading checks."""
    skill = temp_dir / "skill-code-block"
    skill.mkdir()
    skill_md = skill / "SKILL.md"
    # Document has no ## Instructions heading, only a comment inside fenced code block
    skill_md.write_text(
        "---\nname: skill-code-block\ndescription: Code block test\n---\n"
        "# skill-code-block\n"
        "## When to Use\n"
        "```python\n"
        "# Instructions for running code\n"
        "print('hello')\n"
        "```\n"
        "## Not Instructions\n"
        "Some unrelated text.\n",
        encoding="utf-8",
    )
    (skill / "scripts").mkdir()
    (skill / "references").mkdir()

    res = audit_skill(skill)
    # Must correctly flag Instructions as missing despite code block comment and negative heading
    assert "Instructions" in res.missing_sections
    assert res.is_compliant is False

    # Now test with a decorated heading ## **Instructions**
    skill_md.write_text(
        "---\nname: skill-code-block\ndescription: Code block test\n---\n"
        "# skill-code-block\n"
        "## When to Use\n"
        "Use details.\n"
        "## **Instructions**\n"
        "Step 1: run.\n",
        encoding="utf-8",
    )
    res_dec = audit_skill(skill)
    assert "Instructions" not in res_dec.missing_sections
    assert res_dec.is_compliant is True


@pytest.mark.r1
def test_complete_skill_empty_directory(temp_dir):
    """Verify complete_skill successfully initializes an empty directory without deadlocking."""
    empty_skill = temp_dir / "brand-new-skill"
    empty_skill.mkdir()

    # Direct audit with default allow_empty=False raises TARGET_DIR_EMPTY (EC-03-01)
    with pytest.raises(ValueError, match="TARGET_DIR_EMPTY"):
        audit_skill(empty_skill)

    # audit with allow_empty=True returns non-compliant AuditResult
    audit_res = audit_skill(empty_skill, allow_empty=True)
    assert audit_res.is_compliant is False
    assert "name" in audit_res.missing_fields
    assert "scripts" in audit_res.missing_dirs

    # complete_skill succeeds on empty directory and generates full skeleton
    success, diff, modified = complete_skill(empty_skill, dry_run=False)
    assert success is True
    assert (empty_skill / "SKILL.md").is_file()
    assert (empty_skill / "scripts").is_dir()
    assert (empty_skill / "references").is_dir()

    content = (empty_skill / "SKILL.md").read_text(encoding="utf-8")
    assert "name: brand-new-skill" in content
    assert "## When to Use" in content
    assert "## Instructions" in content

    # Re-audit should now be fully compliant
    final_audit = audit_skill(empty_skill)
    assert final_audit.is_compliant is True




@pytest.mark.r1
def test_t_r1_ac_18_auto_fallback_parent_index_audit_and_complete(temp_dir):
    """T-R1-AC-18 (Source: AC-18): Auto-discover parent/index.md when index_path is omitted."""
    parent_index = temp_dir / "index.md"
    parent_index.write_text("# Index\n\n## Overview\nSummary.\n\n## Examples\nDemos.\n", encoding="utf-8")

    skill = temp_dir / "my-skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: my-skill\ndescription: Demo\n---\n# my-skill\n", encoding="utf-8")
    (skill / "scripts").mkdir()
    (skill / "references").mkdir()

    res = audit_skill(skill)
    assert res.is_compliant is False
    assert "Overview" in res.missing_sections
    assert "Examples" in res.missing_sections

    ok, diff_text, _ = complete_skill(skill, dry_run=True)
    assert ok is True
    assert "## Overview" in diff_text
    assert "## Examples" in diff_text


@pytest.mark.r2
def test_t_r2_ec_17_explicit_vs_auto_corrupt_index_md(temp_dir, capsys):
    """T-R2-EC-17 (Source: EC-17): Explicit bad index.md raises IndexSchemaError; auto bad index warns & falls back."""
    skill = temp_dir / "nested" / "my-skill"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: my-skill\ndescription: Demo\n---\n# my-skill\n## When to Use\nNow\n## Instructions\nRun\n",
        encoding="utf-8",
    )
    (skill / "scripts").mkdir()
    (skill / "references").mkdir()

    bad_parent_index = temp_dir / "nested" / "index.md"
    bad_parent_index.write_text("", encoding="utf-8")

    # 1. Explicit bad index still raises IndexSchemaError
    with pytest.raises(IndexSchemaError):
        audit_skill(skill, index_path=bad_parent_index)

    # 2. Implicit auto-discovered bad index warns on stderr and falls back to defaults
    res = audit_skill(skill)
    captured = capsys.readouterr()
    assert res.is_compliant is True
    assert "[WARN]" in captured.err



@pytest.mark.r1
def test_t_r1_ac_23_flexible_index_frontmatter_and_custom_headings(temp_dir):
    """T-R1-AC-23 (Source: AC-23): Parse frontmatter schema, custom English/CJK headings, and bilingual synonyms."""
    # 1. Frontmatter schema with empty recommended_dirs and custom sections
    fm_index = temp_dir / "fm_index.md"
    fm_index.write_text(
        "---\n"
        "required_fields: [name, description, owner]\n"
        "required_sections: [Prerequisites, 安全邊界]\n"
        "recommended_dirs: []\n"
        "---\n"
        "# Custom Skill Schema\n",
        encoding="utf-8",
    )
    schema_fm = parse_index_schema(fm_index)
    assert schema_fm["required_fields"] == ["name", "description", "owner"]
    assert schema_fm["required_sections"] == ["Prerequisites", "安全邊界"]
    assert schema_fm["recommended_dirs"] == []

    skill_ok = temp_dir / "custom-skill"
    skill_ok.mkdir()
    (skill_ok / "SKILL.md").write_text(
        "---\nname: custom-skill\ndescription: Custom\nowner: platform\n---\n"
        "# custom-skill\n## Prerequisites\nPython 3.11\n## 安全邊界\nNo secrets\n",
        encoding="utf-8",
    )
    res_ok = audit_skill(skill_ok, index_path=fm_index)
    assert res_ok.is_compliant is True

    # 2. Markdown body custom sections & directory directives (skip H1 & meta headings)
    body_index = temp_dir / "body_index.md"
    body_index.write_text(
        "# Project Skill Index\n\n"
        "## Recommended Directories\n"
        "- assets\n"
        "- templates\n\n"
        "## Required Fields\n"
        "- name\n\n"
        "## 使用時機\nWhen needed.\n\n"
        "## 操作指南\nFollow steps.\n\n"
        "## Custom Checklist\nCheck items.\n",
        encoding="utf-8",
    )
    schema_body = parse_index_schema(body_index)
    assert schema_body["recommended_dirs"] == ["assets", "templates"]
    assert schema_body["required_fields"] == ["name"]
    assert schema_body["required_sections"] == ["使用時機", "操作指南", "Custom Checklist"]

    # Bilingual synonym matching: When to Use <-> 使用時機, Instructions <-> 操作指南
    skill_bi = temp_dir / "bi-skill"
    skill_bi.mkdir()
    (skill_bi / "SKILL.md").write_text(
        "---\nname: bi-skill\n---\n"
        "# bi-skill\n## When to Use\nNow\n## Instructions\nDo it\n## Custom Checklist\nDone\n",
        encoding="utf-8",
    )
    (skill_bi / "assets").mkdir()
    (skill_bi / "templates").mkdir()
    res_bi = audit_skill(skill_bi, index_path=body_index)
    assert res_bi.is_compliant is True


@pytest.mark.r2
def test_t_r2_ec_24_invalid_frontmatter_index_schema(temp_dir):
    """T-R2-EC-24 (Source: EC-24): Invalid frontmatter field types or empty required_sections raise IndexSchemaError."""
    bad_empty_secs = temp_dir / "empty_secs.md"
    bad_empty_secs.write_text("---\nrequired_sections: []\n---\n# Index\n", encoding="utf-8")
    with pytest.raises(IndexSchemaError, match="INVALID_INDEX_SCHEMA"):
        parse_index_schema(bad_empty_secs)

    bad_type = temp_dir / "bad_type.md"
    bad_type.write_text("---\nrequired_sections: not-a-list\n---\n# Index\n", encoding="utf-8")
    with pytest.raises(IndexSchemaError, match="INVALID_INDEX_SCHEMA"):
        parse_index_schema(bad_type)

    bad_yaml = temp_dir / "bad_yaml.md"
    bad_yaml.write_text("---\nrequired_sections: [unclosed\n---\n# Index\n", encoding="utf-8")
    with pytest.raises(IndexSchemaError, match="INVALID_INDEX_SCHEMA"):
        parse_index_schema(bad_yaml)


@pytest.mark.r2
def test_t_r2_ec_25_cjk_headings_and_negative_qualifiers(temp_dir):
    """T-R2-EC-25 (Source: EC-25): CJK negative qualifiers like 非操作指南 must not satisfy Instructions."""
    from skill_manager.core.indexer import is_section_matching

    assert is_section_matching("Instructions", "操作指南") is True
    assert is_section_matching("Instructions", "非操作指南") is False
    assert is_section_matching("When to Use", "不使用時機") is False
    assert is_section_matching("Examples", "無範例") is False

    idx = temp_dir / "cjk_index.md"
    idx.write_text("# 技能規範\n\n## 建議目錄\n- 無\n\n## 操作指南\n步驟\n", encoding="utf-8")
    schema = parse_index_schema(idx)
    assert schema["recommended_dirs"] == []
    assert schema["required_sections"] == ["操作指南"]


@pytest.mark.r2
def test_t_r2_ec_26_index_recommended_dirs_path_traversal(temp_dir):
    """T-R2-EC-26 (Source: EC-26): Path traversal or absolute paths in recommended_dirs raise INVALID_INDEX_SCHEMA."""
    evil_fm = temp_dir / "evil_fm.md"
    evil_fm.write_text("---\nrecommended_dirs: ['../escape']\n---\n# Index\n## Overview\nHi\n", encoding="utf-8")
    with pytest.raises(IndexSchemaError, match="INVALID_INDEX_SCHEMA"):
        parse_index_schema(evil_fm)

    evil_body = temp_dir / "evil_body.md"
    evil_body.write_text("# Index\n## Recommended Directories\n- /etc\n## Overview\nHi\n", encoding="utf-8")
    with pytest.raises(IndexSchemaError, match="INVALID_INDEX_SCHEMA"):
        parse_index_schema(evil_body)
