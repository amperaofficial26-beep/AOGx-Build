"""Skill pack: paket pengetahuan profesional yang dimuat ke prompt agent.

Setiap :class:`Skill` berisi panduan profesional (standar UI/UX, kode bersih,
pengujian, keamanan, kontrak API, persistensi data) yang dilampirkan ke system
prompt agent sesuai peran dan target build, sehingga hasil AI lebih rapi dan
profesional. Skill dapat ditambahkan dari kode (``register``) atau dari file
Markdown plugin (``load_markdown_dir``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_SKILL_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


@dataclass(frozen=True)
class Skill:
    """Satu paket pengetahuan profesional untuk agent."""

    id: str
    name: str
    description: str
    category: str
    guidance: str
    roles: tuple[str, ...] = ("developer",)
    targets: tuple[str, ...] = ("*",)

    def __post_init__(self) -> None:
        if not _SKILL_ID.match(self.id or ""):
            raise ValueError(f"Skill id must be a lowercase slug: {self.id!r}")
        for field_name in ("name", "description", "category", "guidance"):
            if not str(getattr(self, field_name) or "").strip():
                raise ValueError(f"Skill {self.id!r}: {field_name} must not be empty")
        if len(self.guidance.strip()) < 80:
            raise ValueError(f"Skill {self.id!r}: guidance is too short to be useful")
        for group, values in (("roles", self.roles), ("targets", self.targets)):
            if not values or any(not str(v).strip() for v in values):
                raise ValueError(f"Skill {self.id!r}: {group} must be a non-empty sequence")

    def applies_to(self, role: str, target: str | None = None) -> bool:
        """True bila skill berlaku untuk peran (dan target) tertentu."""
        role_ok = "*" in self.roles or role in self.roles
        target_ok = target is None or "*" in self.targets or target in self.targets
        return role_ok and target_ok

    @classmethod
    def from_markdown(cls, text: str) -> "Skill":
        """Bangun skill dari berkas plugin Markdown ber-frontmatter.

        Format::

            ---
            id: my-skill
            name: My Skill
            description: What it enforces
            category: code_quality
            roles: developer, code_reviewer
            targets: *
            ---
            Guidance body (the professional rules) ...
        """
        parts = text.split("---", 2)
        if len(parts) != 3 or parts[0].strip():
            raise ValueError("Skill markdown must start with a frontmatter block between --- fences")
        meta: dict[str, str] = {}
        for raw_line in parts[1].splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if ":" not in line:
                raise ValueError(f"Invalid frontmatter line: {raw_line!r}")
            key, value = line.split(":", 1)
            meta[key.strip().lower()] = value.strip()
        for required in ("id", "name", "description", "category"):
            if not meta.get(required):
                raise ValueError(f"Skill frontmatter is missing {required!r}")
        body = parts[2].strip()
        roles = tuple(v.strip() for v in meta.get("roles", "developer").split(",") if v.strip())
        targets = tuple(v.strip() for v in meta.get("targets", "*").split(",") if v.strip())
        return cls(
            id=meta["id"],
            name=meta["name"],
            description=meta["description"],
            category=meta["category"],
            guidance=body,
            roles=roles,
            targets=targets,
        )


class SkillRegistry:
    """Koleksi skill yang bisa dicari per peran dan target."""

    def __init__(self) -> None:
        self._skills: dict[str, Skill] = {}

    def register(self, skill: Skill) -> None:
        if skill.id in self._skills:
            raise ValueError(f"Duplicate skill id: {skill.id}")
        self._skills[skill.id] = skill

    def get(self, skill_id: str) -> Skill:
        return self._skills[skill_id]

    def all(self) -> tuple[Skill, ...]:
        return tuple(self._skills.values())

    def for_context(self, role: str, target: str | None = None) -> list[Skill]:
        return [skill for skill in self._skills.values() if skill.applies_to(role, target)]

    def prompt_section(self, role: str, target: str | None = None) -> str:
        """Teks lampiran system prompt untuk peran/target tertentu ("" bila kosong)."""
        skills = self.for_context(role, target)
        if not skills:
            return ""
        lines = [
            "",
            "PROFESSIONAL SKILL PACKS (mandatory standards - apply them while working):",
            "",
        ]
        for skill in skills:
            lines.append(f"## {skill.name}")
            lines.append(skill.guidance.strip())
            lines.append("")
        return "\n".join(lines).rstrip()

    def load_markdown_dir(self, directory: Path, *, strict: bool = True) -> list[str]:
        """Muat semua ``*.md`` di ``directory`` sebagai skill plugin.

        Mengembalikan daftar id yang termuat. Pada ``strict=False``, berkas
        yang frontmatter-nya rusak dilewati tanpa error (aman untuk auto-load).
        """
        loaded: list[str] = []
        for path in sorted(Path(directory).glob("*.md")):
            try:
                skill = Skill.from_markdown(path.read_text(encoding="utf-8"))
            except ValueError:
                if strict:
                    raise
                continue
            self.register(skill)
            loaded.append(skill.id)
        return loaded
