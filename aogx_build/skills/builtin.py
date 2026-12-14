"""Skill pack bawaan: standar profesional yang selalu tersedia bagi agent."""

from __future__ import annotations

from pathlib import Path

from .registry import Skill, SkillRegistry

PROFESSIONAL_UI = Skill(
    id="professional-ui",
    name="Professional UI & UX",
    description="Standar antarmuka profesional: design token konsisten, state lengkap, responsif, aksesibel.",
    category="ui_ux",
    roles=("developer",),
    guidance=(
        "- Use one consistent design system: a single spacing scale, one type scale, and one color palette; "
        "reuse CSS classes/variables instead of one-off inline values.\n"
        "- Text and background colors must keep readable contrast (WCAG AA, at least 4.5:1 for body text).\n"
        "- Establish a clear visual hierarchy: page title, section headings, and exactly one primary action per view; "
        "align components to a shared grid; group related controls together.\n"
        "- Every async action shows a loading or disabled state; every list has an explicit empty state; "
        "every failure shows a short human-readable error message with a next step.\n"
        "- Forms: label above each input (never placeholder-only), inline validation messages, submit disabled "
        "while pending, and a clear success confirmation afterwards.\n"
        "- Layout must work on 360px mobile and desktop without horizontal scrolling; touch targets at least 40px.\n"
        "- Accessibility: semantic markup, visible keyboard focus rings, alt text for images, aria labels for "
        "icon-only buttons, and every action reachable by keyboard.\n"
        "- Professional copy: sentence case, consistent terminology, no lorem ipsum, no TODO or placeholder "
        "text visible to users."
    ),
)

CLEAN_CODE = Skill(
    id="clean-code",
    name="Clean Code & Architecture",
    description="Kode profesional: fungsi kecil fokus tunggal, penanganan error eksplisit, tanpa kode mati.",
    category="code_quality",
    roles=("developer", "code_reviewer", "debugging"),
    guidance=(
        "- Write small, single-purpose functions with descriptive names; extract shared logic instead of "
        "duplicating it.\n"
        "- Handle errors explicitly at trust boundaries (IO, network, parsing, database): never use bare except, "
        "never swallow exceptions silently, and surface an actionable message.\n"
        "- Replace magic numbers/strings with named constants; keep configuration in one place; validate and "
        "normalize inputs at the edge of the system.\n"
        "- Public functions and classes get docstrings; comments explain why, not what.\n"
        "- Ship no dead code: no commented-out blocks, debug prints, unused imports, or unused dependencies.\n"
        "- Keep layers separate: UI code calls service logic, service logic calls storage; never mix rendering, "
        "business rules, and persistence in one function.\n"
        "- Prefer the standard library and the project's existing dependencies over adding new ones."
    ),
)

ROBUST_TESTING = Skill(
    id="robust-testing",
    name="Robust Testing",
    description="Pengujian profesional: perilaku, kasus batas, deterministik, asersi bermakna.",
    category="testing",
    roles=("developer", "testing_engineer", "code_reviewer"),
    guidance=(
        "- Test behavior through the public API, not implementation details; name tests after the behavior: "
        "what_is_tested__condition__expected_result.\n"
        "- Always cover: the happy path, empty input, invalid input, boundary values, and the main error path.\n"
        "- Tests must be deterministic: no real network calls, no wall-clock sleeps, no ordering dependencies "
        "between tests; use temporary directories for files.\n"
        "- Assert meaningful outcomes: returned values, persisted state, and derived fields (for example "
        "created_at timestamps), not just 'no exception was raised'.\n"
        "- Every bug fix ships with a regression test that fails before the fix and passes after it."
    ),
)

SECURITY_BASICS = Skill(
    id="security-basics",
    name="Security Basics",
    description="Keamanan dasar: validasi input, tanpa rahasia di kode, gagal tertutup, hak minimum.",
    category="security",
    roles=("developer", "code_reviewer", "debugging"),
    guidance=(
        "- Never trust user input: validate type, length, and range at the entry point and normalize it "
        "before use.\n"
        "- Never build file paths, shell commands, or queries from raw user input; resolve paths against fixed "
        "base directories and use parameterized queries.\n"
        "- Never hardcode secrets, API keys, or credentials; read them from the environment with safe defaults "
        "and never write them to logs.\n"
        "- Encode output for its context (HTML, SQL, shell) using the framework's escaping helpers.\n"
        "- Fail closed: deny on authentication or authorization errors and prefer explicit allow-lists over "
        "deny-lists.\n"
        "- Apply least privilege: minimal permissions, minimal dependencies, minimal exposed surface."
    ),
)

API_CONTRACT = Skill(
    id="api-contract",
    name="Professional API Contract",
    description="Kontrak API profesional: envelope konsisten, status code tepat, validasi, dokumentasi singkat.",
    category="api",
    roles=("developer", "code_reviewer"),
    guidance=(
        "- Keep one consistent response envelope: success returns {\"data\": ...}; errors return "
        "{\"error\": {\"code\", \"message\", \"details\"}}; use stable snake_case field names everywhere.\n"
        "- Use correct HTTP status codes (200/201/400/401/403/404/409/422/500); validation errors list the "
        "offending field and the reason.\n"
        "- Validate every request body and query parameter; reject unknown or mistyped values with 422; "
        "paginate every list endpoint (limit/offset or cursor).\n"
        "- Make writes idempotent where sensible; format all timestamps as ISO-8601 UTC strings via a named "
        "format constant.\n"
        "- Document every endpoint briefly (method, path, parameters, one example request and response)."
    ),
)

DATA_PERSISTENCE = Skill(
    id="data-persistence",
    name="Professional Data Persistence",
    description="Persistensi profesional: data bertahan restart, skema eksplisit, error DB ditangani.",
    category="data",
    roles=("developer", "testing_engineer", "debugging"),
    guidance=(
        "- Persist every user-created record through the storage/database layer immediately; application data "
        "must survive a server restart and must never live only in web session state.\n"
        "- Define the schema explicitly: named fields, sensible types, NOT NULL where required, plus "
        "created_at/updated_at columns formatted through a named DATE_FORMAT constant.\n"
        "- Handle database errors explicitly (connection failures, constraint violations) and show a recovery "
        "message instead of crashing the request.\n"
        "- Wrap multi-step writes in transactions; add unique constraints for business keys and indexes for "
        "fields you query by.\n"
        "- Reads must be defensive: coalesce missing fields, validate stored types, and fall back to safe "
        "defaults for corrupted rows."
    ),
)

BUILTIN_SKILLS: tuple[Skill, ...] = (
    PROFESSIONAL_UI,
    CLEAN_CODE,
    ROBUST_TESTING,
    SECURITY_BASICS,
    API_CONTRACT,
    DATA_PERSISTENCE,
)

# Folder drop-in untuk skill plugin pihak pengguna (opsional, bisa kosong).
PACKS_DIR = Path(__file__).resolve().parent / "packs"


def builtin_registry() -> SkillRegistry:
    """Registry berisi skill bawaan + skill plugin dari folder ``packs/``."""
    registry = SkillRegistry()
    for skill in BUILTIN_SKILLS:
        registry.register(skill)
    if PACKS_DIR.is_dir():
        registry.load_markdown_dir(PACKS_DIR, strict=False)
    return registry


_BUILTIN = builtin_registry()


def skills_for(role: str, target: str | None = None) -> list[Skill]:
    """Skill bawaan (termasuk plugin) yang berlaku untuk peran/target tertentu."""
    return _BUILTIN.for_context(role, target)


def skill_prompt_section(role: str, target: str | None = None) -> str:
    """Lampiran system prompt berisi skill pack untuk peran/target ("" bila kosong)."""
    return _BUILTIN.prompt_section(role, target)
