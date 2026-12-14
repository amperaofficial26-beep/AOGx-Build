"""Skill pack profesional bawaan untuk agent AOGx Build.

Pakai :func:`skill_prompt_section` untuk melampirkan standar profesional ke
system prompt sebuah peran agent, atau :class:`~aogx_build.skills.registry.SkillRegistry`
untuk menyusun registry sendiri (mis. menambah skill plugin Markdown).
"""

from __future__ import annotations

from .builtin import (
    BUILTIN_SKILLS,
    PACKS_DIR,
    API_CONTRACT,
    CLEAN_CODE,
    DATA_PERSISTENCE,
    PROFESSIONAL_UI,
    ROBUST_TESTING,
    SECURITY_BASICS,
    builtin_registry,
    skill_prompt_section,
    skills_for,
)
from .registry import Skill, SkillRegistry

__all__ = [
    "BUILTIN_SKILLS",
    "PACKS_DIR",
    "API_CONTRACT",
    "CLEAN_CODE",
    "DATA_PERSISTENCE",
    "PROFESSIONAL_UI",
    "ROBUST_TESTING",
    "SECURITY_BASICS",
    "Skill",
    "SkillRegistry",
    "builtin_registry",
    "skill_prompt_section",
    "skills_for",
]
