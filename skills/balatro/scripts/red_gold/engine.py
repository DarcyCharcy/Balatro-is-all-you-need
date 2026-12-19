"""Read only the supplied, visible state. No game client or file access."""


def area(s, key):
    return (s.get(key) or {}).get("cards") or []


def mod(c):
    return c.get("modifier") or {}


def flags(c):
    return c.get("state") or {}


def desc(c):
    return (c.get("value") or {}).get("effect") or ""


def keys(s, z):
    return [c["key"] for c in area(s, z)]


def key(c):
    return c["key"]


def current(s):
    return next(
        (b for b in (s.get("blinds") or {}).values() if b.get("status") in ("CURRENT", "SELECT")),
        {},
    )


# Compatibility for Python 3.9, which lacks int.bit_count.
def popcount(mask):
    return mask.bit_count() if hasattr(int, "bit_count") else bin(mask).count("1")
