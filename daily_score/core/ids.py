from __future__ import annotations

import re
import uuid


def slugify(value: str, fallback: str = "item") -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")
    if not slug:
        slug = fallback
    if slug[0].isdigit():
        slug = f"{fallback}_{slug}"
    return slug


def unique_id(value: str, existing: set[str], fallback: str = "item") -> str:
    base = slugify(value, fallback)
    if base not in existing:
        return base
    for _ in range(100):
        candidate = f"{base}_{uuid.uuid4().hex[:6]}"
        if candidate not in existing:
            return candidate
    raise ValueError("Could not create a unique identifier")
