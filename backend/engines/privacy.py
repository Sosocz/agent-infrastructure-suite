"""Differentially private release of integer statistics, with exact sampling.

Noise is a discrete Gaussian drawn with integers only (Canonne, Kamath and Steinke, "The
Discrete Gaussian for Differential Privacy", NeurIPS 2020): no floating point value is involved,
so rounding cannot leak. For statistics whose joint L2 sensitivity to one unit is D, independent
noise of parameter s2 on each satisfies D^2 / (2 s2) zero-concentrated differential privacy
(zCDP, Bun and Steinke 2016). zCDP losses add up, also when later questions depend on earlier
answers, as long as the total is capped beforehand.
"""

from fractions import Fraction
from math import ceil, isqrt, log, sqrt
from secrets import randbelow

MICRO = 1_000_000


def _bernoulli(p: Fraction):
    return randbelow(p.denominator) < p.numerator


def _bernoulli_exp(x: Fraction):
    """True with probability exp(-x), for x >= 0."""
    while x > 1:
        if not _bernoulli_exp(Fraction(1)):
            return False
        x -= 1
    k = 1
    while _bernoulli(x / k):
        k += 1
    return k % 2 == 1


def _laplace(scale: int):
    """Discrete Laplace: P(y) proportional to exp(-|y| / scale)."""
    while True:
        u = randbelow(scale)
        if not _bernoulli_exp(Fraction(u, scale)):
            continue
        v = 0
        while _bernoulli_exp(Fraction(1)):
            v += 1
        magnitude = u + scale * v
        negative = randbelow(2)
        if negative and magnitude == 0:
            continue
        return -magnitude if negative else magnitude


def discrete_gaussian(s2: Fraction):
    """P(y) proportional to exp(-y^2 / (2 s2)) on the integers."""
    scale = isqrt(s2.numerator // s2.denominator) + 1
    while True:
        y = _laplace(scale)
        if _bernoulli_exp((abs(y) - s2 / scale) ** 2 / (2 * s2)):
            return y


def noise_parameter(sensitivity_squared: int, rho_micro: int) -> Fraction:
    return Fraction(sensitivity_squared * MICRO, 2 * rho_micro)


def release(values: dict[str, int], sensitivity_squared: int, rho_micro: int) -> dict[str, int]:
    s2 = noise_parameter(sensitivity_squared, rho_micro)
    return {k: v + discrete_gaussian(s2) for k, v in values.items()}


def half_width_95(sensitivity_squared: int, rho_micro: int) -> int:
    """Subgaussian tail bound, valid for the discrete Gaussian: P(|noise| >= w) <= 5%."""
    return ceil(sqrt(2 * noise_parameter(sensitivity_squared, rho_micro) * log(40)))


def epsilon(rho_micro: int, delta: float) -> float:
    """(epsilon, delta) guarantee implied by the total zCDP loss (Bun and Steinke 2016)."""
    rho = rho_micro / MICRO
    return rho + 2 * sqrt(rho * log(1 / delta))
