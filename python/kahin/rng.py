"""Deterministic random numbers shared with the C# core (see docs/RULES.md §2)."""

MASK64 = (1 << 64) - 1


class Rng:
    """SplitMix64. Identical to Kahin.Core.Rng in C#."""

    __slots__ = ("state",)

    def __init__(self, seed: int):
        self.state = seed & MASK64

    def next_u64(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> 31)

    def next_int(self, n: int) -> int:
        if n <= 0:
            raise ValueError("n must be positive")
        return (self.next_u64() >> 32) % n

    def clone(self) -> "Rng":
        r = Rng(0)
        r.state = self.state
        return r


def fnv1a64(text: str) -> int:
    h = 0xCBF29CE484222325
    for b in text.encode("utf-8"):
        h ^= b
        h = (h * 0x100000001B3) & MASK64
    return h


def derive(base: int, k: int) -> int:
    """Seed for run k of a series identified by base (RULES.md §2)."""
    return Rng((base ^ ((k * 0xD1B54A32D192ED03) & MASK64)) & MASK64).next_u64()
