"""Edwards25519 arithmetic from the curve equation, and published signature vectors."""

from hashlib import sha512

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

P = 2**255 - 19
D = -121665 * pow(121666, -1, P) % P
I = pow(2, (P - 1) // 4, P)
ORDER = 2**252 + 27742317777372353535851937790883648493


def add(a, b):
    (x1, y1), (x2, y2) = a, b
    k = D * x1 * x2 * y1 * y2 % P
    return (
        (x1 * y2 + x2 * y1) * pow(1 + k, -1, P) % P,
        (y1 * y2 + x1 * x2) * pow(1 - k, -1, P) % P,
    )


def times(n, point):
    result = (0, 1)
    while n:
        if n & 1:
            result = add(result, point)
        point, n = add(point, point), n >> 1
    return result


def lift(y):
    """A point with this y, or None."""
    square = (y * y - 1) * pow(D * y * y + 1, -1, P) % P
    x = pow(square, (P + 3) // 8, P)
    if x * x % P != square:
        x = x * I % P
    return (x, y) if x * x % P == square else None


def small_order_points():
    # The prime-order part of any point vanishes after ORDER additions; what stays is torsion.
    points = {times(ORDER, point) for y in range(2, 40) if (point := lift(y))}
    points |= {add(a, b) for a in points for b in points}
    return points


def test_eight_torsion_points():
    points = small_order_points()
    assert len(points) == 8
    assert all(times(8, point) == (0, 1) for point in points)


def test_rfc8032_vector_against_independent_arithmetic():
    seed = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
    key = Ed25519PrivateKey.from_private_bytes(seed)
    signature = key.sign(b"")
    assert signature.hex() == (
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
    )
    scalar = int.from_bytes(sha512(seed).digest()[:32], "little")
    scalar = scalar & (2**254 - 8) | 2**254
    base = lift(4 * pow(5, -1, P) % P)
    base = base if base[0] % 2 == 0 else (P - base[0], base[1])
    x, y = times(scalar, base)
    assert key.public_key().public_bytes_raw() == (y | (x & 1) << 255).to_bytes(32, "little")
