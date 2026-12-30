"""WSG reader adapted from the project BL2 Mod Server 0.10.15 save_backup._verify_wsg. Requires the matching app/lzo1x.py."""
from hashlib import sha1
from zlib import crc32
from struct import unpack_from
import lzo1x
_INVALID="Invalid WSG"


def decode_wsg(data):
    """Return decoded PC data only after WSG integrity checks. Bound both decoders."""
    if sha1(data[20:]).digest() != data[:20]:
        raise ValueError(_INVALID)
    block = lzo1x.decode(data[24:], int.from_bytes(data[20:24], "big"))
    if (len(block) <= 19 or int.from_bytes(block[:4], "big") != len(block)-4
            or block[4:7] != b"WSG"):
        raise ValueError(_INVALID)
    version, checksum, size = unpack_from("<III", block, 7)
    if version != 2 or not 0 < size <= 1048576:
        raise ValueError(_INVALID)
    bits = ((byte >> shift) & 1 for byte in block[19:] for shift in range(7, -1, -1))
    nodes = iter(range(511))  # At most 256 byte values and 255 branches.

    def tree(depth):
        next(nodes)
        if depth > 255:
            raise ValueError(_INVALID)
        if not next(bits):
            return tree(depth+1), tree(depth+1)
        value = 0
        for _ in range(8):
            value = 2*value + next(bits)
        return value

    root = tree(0)
    decoded = bytearray()
    for _ in range(size):
        node = root
        while isinstance(node, tuple):
            node = node[next(bits)]
        decoded.append(node)
    if crc32(decoded) != checksum:
        raise ValueError(_INVALID)
    return bytes(decoded)
