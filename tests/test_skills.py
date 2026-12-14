from __future__ import annotations

import pytest

from aogx_build.agents.developer import developer_system_prompt
from aogx_build.agents.reviewer import review_system_prompt
from aogx_build.skills import (
    BUILTIN_SKILLS,
    Skill,
    SkillRegistry,
    builtin_registry,
    skill_prompt_section,
    skills_for,
)

VALID_MARKDOWN = """---
id: custom-spec-discipline
name: Spec Discipline
description: Menjaga implementasi tetap setia pada spesifikasi.
category: code_quality
roles: developer
targets: static_web
---

- Implement exactly the specified features, nothing more.
- When the spec is ambiguous, pick the simplest reading and note the assumption.
"""


def make_skill(**overrides) -> Skill:
    payload = {
        "id": "demo-skill",
        "name": "Demo Skill",
        "description": "Skill untuk pengujian.",
        "category": "code_quality",
        "guidance": "- Always do the professional thing with care and precision. " * 3,
        "roles": ("developer",),
        "targets": ("*",),
    }
    payload.update(overrides)
    return Skill(**payload)


def test_builtin_skills_are_complete_and_professional():
    assert len(BUILTIN_SKILLS) >= 6
    ids = [skill.id for skill in BUILTIN_SKILLS]
    assert len(ids) == len(set(ids))
    for skill in BUILTIN_SKILLS:
        assert skill.name and skill.description and skill.category
        assert len(skill.guidance) >= 200, f"{skill.id}: guidance too thin"
        assert skill.roles and skill.targets
        assert builtin_registry().get(skill.id) is skill


def test_skill_prompt_section_covers_developer_with_all_packs():
    section = skill_prompt_section("developer")
    assert "PROFESSIONAL SKILL PACKS" in section
    for skill in BUILTIN_SKILLS:
        assert skill.name in section, f"{skill.name} must reach the developer prompt"


def test_skill_prompt_section_filters_by_role():
    tester_section = skill_prompt_section("testing_engineer")
    assert "Robust Testing" in tester_section
    assert "Professional Data Persistence" in tester_section
    assert "Professional UI & UX" not in tester_section
    assert "Professional API Contract" not in tester_section
    assert skill_prompt_section("accountant") == ""


def test_skill_prompt_section_filters_by_target():
    registry = SkillRegistry()
    skill = make_skill(targets=("static_web",))
    registry.register(skill)
    assert "Demo Skill" in registry.prompt_section("developer", target="static_web")
    assert registry.prompt_section("developer", target="streamlit") == ""


def test_role_wildcard_applies_to_any_role():
    skill = make_skill(roles=("*",))
    assert skill.applies_to("release_manager")
    assert skill.applies_to("testing_engineer", target="flask")


def test_duplicate_skill_registration_rejected():
    registry = SkillRegistry()
    registry.register(make_skill())
    with pytest.raises(ValueError, match="Duplicate skill id"):
        registry.register(make_skill())


def test_invalid_skill_rejected():
    with pytest.raises(ValueError):
        make_skill(id="Not A Slug")
    with pytest.raises(ValueError):
        make_skill(guidance="too short")
    with pytest.raises(ValueError):
        make_skill(roles=())
    with pytest.raises(ValueError):
        make_skill(guidance="   ")


def test_skill_from_markdown_roundtrip():
    skill = Skill.from_markdown(VALID_MARKDOWN)
    assert skill.id == "custom-spec-discipline"
    assert skill.roles == ("developer",)
    assert skill.targets == ("static_web",)
    assert "specified features" in skill.guidance
    assert skill.applies_to("developer", "static_web")
    assert not skill.applies_to("developer", "fastapi")


def test_skill_from_markdown_rejects_missing_frontmatter():
    with pytest.raises(ValueError):
        Skill.from_markdown("# Just a heading\n\nNo frontmatter here.\n")


def test_load_markdown_dir_strict_and_lenient(tmp_path):
    (tmp_path / "good.md").write_text(VALID_MARKDOWN, encoding="utf-8")
    (tmp_path / "broken.md").write_text("---\nid: broken\n---\n", encoding="utf-8")
    lenient = SkillRegistry()
    loaded = lenient.load_markdown_dir(tmp_path, strict=False)
    assert loaded == ["custom-spec-discipline"]
    strict = SkillRegistry()
    with pytest.raises(ValueError):
        strict.load_markdown_dir(tmp_path, strict=True)


def test_developer_system_prompt_keeps_contract_and_adds_skills():
    prompt = developer_system_prompt("streamlit")
    # Kontrak kualitas lama harus tetap ada (dipakai tes pipeline lain).
    assert "senior software engineer" in prompt
    assert "(1) persist application data" in prompt
    assert "(6) include unit tests that assert behavior AND derived fields" in prompt
    # Skill pack profesional kini ikut terlampir.
    assert "PROFESSIONAL SKILL PACKS" in prompt
    assert "Professional UI & UX" in prompt
    assert "Security Basics" in prompt


def test_review_system_prompt_keeps_contract_and_adds_skills():
    prompt = review_system_prompt()
    assert "independent code reviewer" in prompt
    assert "concrete failure scenario" in prompt
    assert "PROFESSIONAL SKILL PACKS" in prompt
    assert "Clean Code & Architecture" in prompt
    assert "Robust Testing" in prompt


def test_skills_for_returns_matching_builtin_packs():
    names = [skill.id for skill in skills_for("debugging")]
    assert "clean-code" in names
    assert "security-basics" in names
    assert "professional-ui" not in names
