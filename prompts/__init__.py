"""Compose the versioned prompt sections used by every entry point."""

from pathlib import Path

DEFAULT_VERSION = "v2"
PROMPT_ROOT = Path(__file__).resolve().parent
VERSIONS = tuple(sorted(path.name for path in PROMPT_ROOT.glob("v[0-9]*") if path.is_dir()))
VARIANTS = ("baseline", "structured", "few-shot")


def system_prompt(variant, data, version=DEFAULT_VERSION):
    if version not in VERSIONS or variant not in VARIANTS:
        raise ValueError(f"Unknown prompt version or variant: {version}/{variant}")
    directory = PROMPT_ROOT / version
    sections = []
    for name in VARIANTS[:VARIANTS.index(variant) + 1]:
        section = (directory / f"{name}.md").read_text(encoding="utf-8").removesuffix("\n")
        sections.append(section.format(
            timezone=data.timezone.key, start_date=data.start.date(), end_date=data.end.date()
        ))
    return "\n\n".join(sections)
