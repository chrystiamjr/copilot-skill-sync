from __future__ import annotations

from pathlib import Path

import pytest

from copilot_skill_sync.runtimes import get_adapter
from copilot_skill_sync.runtimes.base import ConsolidationError, insert_after_frontmatter
from copilot_skill_sync.runtimes.codex import CodexAdapter

# ---------------------------------------------------------------------------
# insert_after_frontmatter
# ---------------------------------------------------------------------------


def test_insert_after_frontmatter_basic() -> None:
    content = "---\ndescription: foo\n---\nBody.\n"
    result = insert_after_frontmatter(content, "INJECTED")
    assert result == "---\ndescription: foo\n---\n\nINJECTED\n\nBody.\n"


def test_insert_after_frontmatter_no_frontmatter_appends() -> None:
    content = "Body only.\n"
    result = insert_after_frontmatter(content, "INJECTED")
    assert result == "Body only.\n\nINJECTED\n"


def test_insert_after_frontmatter_body_separator_not_treated_as_frontmatter() -> None:
    """A `---` inside the body must not be treated as a frontmatter fence."""
    content = "Body text.\n\n---\n\nMore text.\n"
    result = insert_after_frontmatter(content, "INJECTED")
    # No leading ---, so appends
    assert result.startswith("Body text.")
    assert result.endswith("INJECTED\n")


def test_insert_after_frontmatter_unclosed_frontmatter_appends() -> None:
    content = "---\ndescription: foo\n"
    result = insert_after_frontmatter(content, "INJECTED")
    assert result.endswith("INJECTED\n")


def test_insert_double_injection_order() -> None:
    """Second call inserts before first — context ends up before base.md (shell parity)."""
    content = "---\ndescription: foo\n---\nBody.\n"
    after_base = insert_after_frontmatter(content, "BASE")
    after_both = insert_after_frontmatter(after_base, "CONTEXT")
    assert after_both.index("CONTEXT") < after_both.index("BASE")


# ---------------------------------------------------------------------------
# discover_skills
# ---------------------------------------------------------------------------


def test_discover_skills_basic(tmp_path: Path) -> None:
    (tmp_path / "skill-a").mkdir()
    (tmp_path / "skill-b").mkdir()
    assert CodexAdapter().discover_skills(tmp_path) == ["skill-a", "skill-b"]


def test_discover_skills_excludes_infrastructure(tmp_path: Path) -> None:
    (tmp_path / "skill-a").mkdir()
    (tmp_path / "_shared").mkdir()
    (tmp_path / "_base.md").write_text("")
    (tmp_path / ".hidden").mkdir()
    assert CodexAdapter().discover_skills(tmp_path) == ["skill-a"]


def test_discover_skills_empty(tmp_path: Path) -> None:
    assert CodexAdapter().discover_skills(tmp_path) == []


def test_discover_skills_sorted(tmp_path: Path) -> None:
    for name in ["zzz", "aaa", "mmm"]:
        (tmp_path / name).mkdir()
    assert CodexAdapter().discover_skills(tmp_path) == ["aaa", "mmm", "zzz"]


# ---------------------------------------------------------------------------
# Helper: build a minimal codex source dir
# ---------------------------------------------------------------------------


def make_codex_source(
    root: Path,
    skill_name: str,
    skill_md: str = "---\ndescription: test\n---\nBody.\n",
    references: dict[str, str] | None = None,
    loose: dict[str, str] | None = None,
    eager_markers: list[str] | None = None,
    base_md: str | None = None,
    shared: dict[str, str] | None = None,
) -> tuple[Path, Path]:
    """Returns (source_dir, out_dir)."""
    src = root / "src"
    skill_src = src / skill_name
    skill_src.mkdir(parents=True)

    # Add @eager markers to skill_md if provided
    body = skill_md
    if eager_markers:
        markers = "\n".join(f"<!-- @eager: {f} -->" for f in eager_markers)
        body = body.rstrip("\n") + "\n\n" + markers + "\n"
    (skill_src / "SKILL.md").write_text(body)

    if references:
        refs_dir = skill_src / "references"
        refs_dir.mkdir()
        for fname, content in references.items():
            (refs_dir / fname).write_text(content)

    if loose:
        for fname, content in loose.items():
            (skill_src / fname).write_text(content)

    if base_md is not None:
        (src / "_base.md").write_text(base_md)

    if shared:
        shared_dir = src / "_shared"
        shared_dir.mkdir()
        for fname, content in shared.items():
            (shared_dir / fname).write_text(content)

    out = root / "out"
    out.mkdir()
    return src, out


# ---------------------------------------------------------------------------
# consolidate — Codex
# ---------------------------------------------------------------------------


def test_consolidate_basic(tmp_path: Path) -> None:
    src, out = make_codex_source(tmp_path, "my-skill")
    adapter = CodexAdapter()
    adapter.consolidate("my-skill", src, out, Path("/no/context"), "lazy")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert "Body." in result


def test_consolidate_with_references(tmp_path: Path) -> None:
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        references={"01-ref.md": "Ref content.", "02-ref.md": "Second ref."},
    )
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert "Ref content." in result
    assert "Second ref." in result
    assert result.index("Ref content.") < result.index("Second ref.")


def test_consolidate_references_sorted(tmp_path: Path) -> None:
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        references={"zzz.md": "ZZZ", "aaa.md": "AAA"},
    )
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert result.index("AAA") < result.index("ZZZ")


def test_consolidate_with_eager_files(tmp_path: Path) -> None:
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        loose={"extra.md": "Extra content."},
        eager_markers=["extra.md"],
    )
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert "Extra content." in result
    assert "---" in result  # separator present


def test_consolidate_eager_file_not_found_warns(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        eager_markers=["missing.md"],
    )
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    assert "warn" in capsys.readouterr().err


def test_consolidate_loose_files_copied(tmp_path: Path) -> None:
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        loose={"loose.md": "Loose content."},
    )
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    assert (out / "my-skill" / "loose.md").exists()


def test_consolidate_loose_files_copied_when_only_loose_files(tmp_path: Path) -> None:
    """Loose file copy must not depend on SKILL.md write having created out_skill_dir first.

    Validates R1 fix: out_skill_dir.mkdir() is called explicitly before the copy loop,
    not implicitly via perform_consolidation.
    """
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        loose={"extra.md": "Extra content."},
    )
    # Manually pre-create out but NOT the skill subdir — copy must still succeed
    (out / "my-skill").mkdir(parents=True, exist_ok=True)
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    assert (out / "my-skill" / "extra.md").exists()


def test_consolidate_eager_not_copied_again(tmp_path: Path) -> None:
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        loose={"eager.md": "Eager content."},
        eager_markers=["eager.md"],
    )
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    assert not (out / "my-skill" / "eager.md").exists()


def test_consolidate_with_base_md(tmp_path: Path) -> None:
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        base_md="Base instructions.",
    )
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert "Base instructions." in result
    assert result.index("---") < result.index("Base instructions.")


def test_consolidate_eager_context_injection(tmp_path: Path) -> None:
    src, out = make_codex_source(tmp_path, "my-skill")
    ctx = tmp_path / "AGENTS.md"
    ctx.write_text("Agent context.")
    CodexAdapter().consolidate("my-skill", src, out, ctx, "eager")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert "Agent context." in result


def test_consolidate_lazy_context_not_injected(tmp_path: Path) -> None:
    src, out = make_codex_source(tmp_path, "my-skill")
    ctx = tmp_path / "AGENTS.md"
    ctx.write_text("Agent context.")
    CodexAdapter().consolidate("my-skill", src, out, ctx, "lazy")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert "Agent context." not in result


def test_consolidate_context_before_base_in_output(tmp_path: Path) -> None:
    """Context goes before _base.md — shell parity: base injected first, context second."""
    src, out = make_codex_source(tmp_path, "my-skill", base_md="BASE_CONTENT")
    ctx = tmp_path / "AGENTS.md"
    ctx.write_text("CONTEXT_CONTENT")
    CodexAdapter().consolidate("my-skill", src, out, ctx, "eager")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert result.index("CONTEXT_CONTENT") < result.index("BASE_CONTENT")


def test_consolidate_with_shared_file(tmp_path: Path) -> None:
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        # SKILL.md body references "helper" by name
        skill_md="---\ndescription: test\n---\nUse helper for things.\n",
        shared={"helper.md": "Shared helper content."},
    )
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert "Shared helper content." in result


def test_consolidate_shared_not_included_when_not_referenced(tmp_path: Path) -> None:
    src, out = make_codex_source(
        tmp_path,
        "my-skill",
        shared={"unrelated.md": "Not referenced content."},
    )
    CodexAdapter().consolidate("my-skill", src, out, Path("/no/ctx"), "lazy")
    result = (out / "my-skill" / "SKILL.md").read_text()
    assert "Not referenced content." not in result


def test_consolidate_missing_skill_md_raises(tmp_path: Path) -> None:
    src = tmp_path / "src"
    (src / "empty-skill").mkdir(parents=True)
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ConsolidationError, match="SKILL.md not found"):
        CodexAdapter().consolidate("empty-skill", src, out, Path("/no/ctx"), "lazy")


# ---------------------------------------------------------------------------
# compute_checksum — Codex
# ---------------------------------------------------------------------------


def test_checksum_changes_with_skill_md(tmp_path: Path) -> None:
    src, out = make_codex_source(tmp_path, "s", skill_md="---\ndescription: v1\n---\nV1\n")
    c1 = CodexAdapter().compute_checksum("s", src, Path("/no/ctx"), "lazy")
    (src / "s" / "SKILL.md").write_text("---\ndescription: v2\n---\nV2\n")
    c2 = CodexAdapter().compute_checksum("s", src, Path("/no/ctx"), "lazy")
    assert c1 != c2


def test_checksum_eager_includes_context(tmp_path: Path) -> None:
    src, out = make_codex_source(tmp_path, "s")
    ctx = tmp_path / "AGENTS.md"
    ctx.write_text("Context.")
    c_lazy = CodexAdapter().compute_checksum("s", src, ctx, "lazy")
    c_eager = CodexAdapter().compute_checksum("s", src, ctx, "eager")
    assert c_lazy != c_eager


def test_checksum_includes_shared_files(tmp_path: Path) -> None:
    src, out = make_codex_source(
        tmp_path,
        "s",
        skill_md="---\ndescription: test\n---\nUse helper.\n",
        shared={"helper.md": "v1"},
    )
    c1 = CodexAdapter().compute_checksum("s", src, Path("/no/ctx"), "lazy")
    (src / "_shared" / "helper.md").write_text("v2")
    c2 = CodexAdapter().compute_checksum("s", src, Path("/no/ctx"), "lazy")
    assert c1 != c2


def test_checksum_stable_when_nothing_changes(tmp_path: Path) -> None:
    src, _ = make_codex_source(tmp_path, "s")
    c1 = CodexAdapter().compute_checksum("s", src, Path("/no/ctx"), "lazy")
    c2 = CodexAdapter().compute_checksum("s", src, Path("/no/ctx"), "lazy")
    assert c1 == c2


# ---------------------------------------------------------------------------
# get_adapter factory
# ---------------------------------------------------------------------------


def test_get_adapter_codex() -> None:
    assert isinstance(get_adapter("codex"), CodexAdapter)


def test_get_adapter_unknown_raises() -> None:
    with pytest.raises(ValueError, match="unknown runtime"):
        get_adapter("gpt")


# ---------------------------------------------------------------------------
# discover_skills — file at root not returned
# ---------------------------------------------------------------------------


def test_discover_skills_ignores_files_at_root(tmp_path: Path) -> None:
    """A .md file at the source root must not be returned as a skill name."""
    (tmp_path / "skill-a").mkdir()
    (tmp_path / "README.md").write_text("not a skill", encoding="utf-8")

    result = CodexAdapter().discover_skills(tmp_path)

    assert result == ["skill-a"]
    assert "README.md" not in result


# ---------------------------------------------------------------------------
# insert_after_frontmatter — empty string input
# ---------------------------------------------------------------------------


def test_insert_after_frontmatter_empty_string() -> None:
    """Empty string has no frontmatter — inject appended."""
    result = insert_after_frontmatter("", "INJECT")
    assert result == "\nINJECT\n"
