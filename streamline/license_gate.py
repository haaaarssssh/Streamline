"""License gate: record approved set mein tabhi jaayega jab license known ho AND training ki permission ho."""
ALLOWED_LICENSES = {"MIT", "Apache-2.0", "BSD-3-Clause", "CC0-1.0", "CC-BY-4.0"}


def check(rec):
    """Allowed ho to None return karta hai, warna block hone ki wajah (text)."""
    license_id = rec.get("license_id")
    if not license_id:
        return "missing_license"
    if license_id not in ALLOWED_LICENSES:
        return "invalid_license:" + str(license_id)

    usage = rec.get("permitted_usage")
    if not isinstance(usage, list) or "training" not in usage:
        return "usage_not_permitted"
    return None
