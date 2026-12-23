"""Flat SHA-256 and ordered binary Merkle tree over fixed-sized byte chunks."""

from hashlib import sha256
from hmac import compare_digest


def fingerprint(content: bytes, chunk_size: int = 65536) -> dict:
    if (
        type(chunk_size) is not int
        or not 1 <= chunk_size <= 2**24
        or not isinstance(content, bytes)
    ):
        raise ValueError("invalid_content_or_chunk")
    flat = sha256()
    view = memoryview(content)
    stack = []
    for i, start in enumerate(range(0, len(content), chunk_size), 1):
        block = view[start : start + chunk_size]
        flat.update(block)
        leaf = sha256(b"\x00")
        leaf.update(block)
        digest = leaf.digest()
        # Merge equal-size adjacent subtrees on each binary carry.
        while i % 2 == 0:
            digest = sha256(b"\x01" + stack.pop() + digest).digest()
            i //= 2
        stack.append(digest)
    root = stack.pop() if stack else sha256(b"").digest()
    while stack:
        root = sha256(b"\x01" + stack.pop() + root).digest()
    return {
        "bytes": len(content),
        "chunk_size": chunk_size,
        "sha256": flat.hexdigest(),
        "merkle_root": root.hex(),
    }


def verify(content: bytes, expected: dict) -> bool:
    actual = fingerprint(content, expected["chunk_size"])
    return (
        actual["bytes"] == expected["bytes"]
        and compare_digest(actual["sha256"], expected["sha256"])
        and compare_digest(actual["merkle_root"], expected["merkle_root"])
    )


class Stream:
    """One block buffer and one subtree per set bit of the block count."""

    def __init__(self, chunk_size=65536, index=None):
        if type(chunk_size) is not int or not 1 <= chunk_size <= 2**24:
            raise ValueError("invalid_chunk")
        if index is not None and (type(index) is not int or index < 0):
            raise ValueError("invalid_index")
        self.size = chunk_size
        self.index = index
        self.buffer = bytearray()
        self.flat = sha256()
        self.total = self.count = 0
        self.stack = []
        self.path = []
        self.closed = False

    def _merge(self, left, right):
        a, b = left[0], right[0]
        if left[1]:
            self.path.append(b.hex())
        if right[1]:
            self.path.append(a.hex())
        return (sha256(b"\x01" + a + b).digest(), left[1] or right[1])

    def _push(self):
        node = (sha256(b"\x00" + self.buffer).digest(), self.index == self.count)
        self.buffer.clear()
        self.count += 1
        i = self.count
        while i % 2 == 0:
            node = self._merge(self.stack.pop(), node)
            i //= 2
        self.stack.append(node)

    def update(self, part):
        if self.closed or not isinstance(part, (bytes, bytearray)):
            raise ValueError("invalid_stream")
        self.flat.update(part)
        self.total += len(part)
        view = memoryview(part)
        while view:
            split = min(len(view), self.size - len(self.buffer))
            self.buffer.extend(view[:split])
            view = view[split:]
            if len(self.buffer) == self.size:
                self._push()

    def finish(self):
        if self.closed:
            raise ValueError("stream_closed")
        self.closed = True
        if self.buffer:
            self._push()
        if self.index is not None and self.index >= self.count:
            raise ValueError("invalid_index")
        node = self.stack.pop() if self.stack else (sha256(b"").digest(), False)
        while self.stack:
            node = self._merge(self.stack.pop(), node)
        result = {
            "bytes": self.total,
            "chunk_size": self.size,
            "sha256": self.flat.hexdigest(),
            "merkle_root": node[0].hex(),
        }
        if self.index is not None:
            result.update(index=self.index, path=self.path)
        return result


def fingerprint_stream(parts, chunk_size=65536, *, index=None):
    stream = Stream(chunk_size, index)
    for part in parts:
        stream.update(part)
    return stream.finish()


def verify_block(block, index, path, expected):
    """Derive branch directions from the trusted byte length, block size and index."""
    size = expected["chunk_size"]
    length = expected["bytes"]
    count = (length + size - 1) // size
    if (
        type(index) is not int
        or not 0 <= index < count
        or len(block) != min(size, length - index * size)
    ):
        return False
    node = sha256(b"\x00" + block).digest()
    it = iter(path)
    while count > 1:
        if index % 2 or index + 1 < count:
            sibling = next(it, None)
            if not isinstance(sibling, str) or len(sibling) != 64:
                return False
            try:
                raw = bytes.fromhex(sibling)
            except ValueError:
                return False
            if len(raw) != 32:
                return False
            node = sha256(b"\x01" + (raw + node if index % 2 else node + raw)).digest()
        count = (count + 1) // 2
        index //= 2
    return not any(True for _ in it) and compare_digest(node.hex(), expected["merkle_root"])
