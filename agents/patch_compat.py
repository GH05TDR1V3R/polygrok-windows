"""
Shim de compatibilidad Python 3.10 -> 3.11
Inyecta UTC, StrEnum, Self, assert_never, TypeAlias necesarios para polymarket-client.
"""
import sys, datetime, typing, enum
try:
    import typing_extensions
except ImportError:
    typing_extensions = typing

if not hasattr(datetime, "UTC"):
    datetime.UTC = datetime.timezone.utc

for n in ("Self", "assert_never", "TypeAlias", "LiteralString", "Never", "reveal_type"):
    if not hasattr(typing, n) and hasattr(typing_extensions, n):
        setattr(typing, n, getattr(typing_extensions, n))

if not hasattr(enum, "StrEnum"):
    class StrEnum(str, enum.Enum):
        pass
    enum.StrEnum = StrEnum
