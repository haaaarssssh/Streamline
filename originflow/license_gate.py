"""Licence gate: a record may enter the approved set only with a known licence AND training permission."""
ALLOWED_LICENSES = {"MIT", "Apache-2.0", "BSD-3-Clause", "CC0-1.0", "CC-BY-4.0"}


def check(rec):
    """Return None if allowed, else the reason it is blocked."""
    lic = rec.get("license_id")
    if not lic:
        return "missing_license"
    if lic not in ALLOWED_LICENSES:
        return f"invalid_license:{lic}"
    usage = rec.get("permitted_usage")
    if not isinstance(usage, list) or "training" not in usage:
        return "usage_not_permitted"
    return None
