"""Finite moment bounds for a voting rule, with witnesses on failure counts."""

from fractions import Fraction
from itertools import combinations
from math import comb


def extrema(n, threshold, p, pair):
    """Common marginal p and common joint pair error probability. Exact finite reference."""
    if (
        type(n) is not int
        or type(threshold) is not int
        or not 2 <= n <= 24
        or not 1 <= threshold <= n
        or not isinstance(p, Fraction)
        or not isinstance(pair, Fraction)
        or not 0 <= pair <= p <= 1
    ):
        raise ValueError("use exact fractions and 2 to 24 participants")
    mean = n * p
    square = n * (n - 1) * pair + mean

    def mass(i, j, k):
        return (square - (j + k) * mean + j * k) / ((i - j) * (i - k))

    smallest = largest = None
    for a, b, c in combinations(range(n + 1), 3):
        witness = {a: mass(a, b, c), b: mass(b, a, c), c: mass(c, a, b)}
        if min(witness.values()) < 0:
            continue
        value = sum((v for i, v in witness.items() if i >= threshold), Fraction())
        if smallest is None or value < smallest[0]:
            smallest = (value, witness)
        if largest is None or value > largest[0]:
            largest = (value, witness)
    if smallest is None:
        raise ValueError("infeasible moments")
    return smallest, largest


if __name__ == "__main__":
    for size in (3, 5, 9, 15):
        p = Fraction(1, 10)
        k = size // 2 + 1
        independent = sum(comb(size, i) * p**i * (1 - p) ** (size - i) for i in range(k, size + 1))
        print(size, "independent", float(independent))
        for pair in (p * p, (p * p + p) / 2):
            lo, hi = extrema(size, k, p, pair)
            print("joint", pair, "range", lo[0], hi[0], "worst", hi[1])
