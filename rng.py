"""Deterministic generator compatible with std::mt19937 and libstdc++ shuffle."""

import os


class Mt19937:
    """The 32-bit Mersenne Twister used by C++ ``std::mt19937``."""

    SIZE = 624
    PERIOD = 397
    MATRIX_A = 0x9908B0DF
    UPPER_MASK = 0x80000000
    LOWER_MASK = 0x7FFFFFFF
    MASK32 = 0xFFFFFFFF

    def __init__(self, seed: int):
        self.state = [0] * self.SIZE
        self.state[0] = seed & self.MASK32
        for index in range(1, self.SIZE):
            previous = self.state[index - 1]
            self.state[index] = (
                1812433253 * (previous ^ (previous >> 30)) + index
            ) & self.MASK32
        self.index = self.SIZE

    @classmethod
    def from_entropy(cls) -> "Mt19937":
        return cls(int.from_bytes(os.urandom(4), "little"))

    def next_u32(self) -> int:
        if self.index == self.SIZE:
            for index in range(self.SIZE):
                value = (self.state[index] & self.UPPER_MASK) | (
                    self.state[(index + 1) % self.SIZE] & self.LOWER_MASK
                )
                self.state[index] = (
                    self.state[(index + self.PERIOD) % self.SIZE]
                    ^ (value >> 1)
                    ^ (self.MATRIX_A if value & 1 else 0)
                )
            self.index = 0

        value = self.state[self.index]
        value ^= value >> 11
        value ^= (value << 7) & 0x9D2C5680
        value ^= (value << 15) & 0xEFC60000
        value ^= value >> 18
        self.index += 1
        return value & self.MASK32


def uniform(random: Mt19937, upper: int) -> int:
    """Return an integer in ``[0, upper)`` using libstdc++'s Lemire downscaling."""
    if upper <= 1:
        return 0
    threshold = ((1 << 32) - upper) % upper
    product = random.next_u32() * upper
    low = product & Mt19937.MASK32
    if low < upper:
        while low < threshold:
            product = random.next_u32() * upper
            low = product & Mt19937.MASK32
    return product >> 32


def shuffle(items: list, random: Mt19937) -> None:
    """Shuffle in place exactly like ``std::shuffle`` on libstdc++."""
    length = len(items)
    if length < 2:
        return
    if length % 2 == 0:
        first = uniform(random, 2)
        items[1], items[first] = items[first], items[1]
        index = 2
        while index < length:
            lower = index + 1
            upper = lower + 1
            combined = uniform(random, lower * upper)
            first_swap = combined // upper
            second_swap = combined % upper
            items[index], items[first_swap] = items[first_swap], items[index]
            items[index + 1], items[second_swap] = (
                items[second_swap],
                items[index + 1],
            )
            index += 2
    else:
        for index in range(1, length):
            other = uniform(random, index + 1)
            items[index], items[other] = items[other], items[index]
