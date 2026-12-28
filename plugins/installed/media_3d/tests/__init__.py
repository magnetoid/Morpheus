"""A .glb small enough to write by hand, for the tests here."""

from __future__ import annotations

import json
import struct


def make_glb(extra: dict | None = None, *, body: bytes = b'\0' * 36) -> bytes:
    """One triangle: header, JSON part, binary part."""
    parts = {
        'asset': {'version': '2.0'},
        'scene': 0,
        'scenes': [{'nodes': [0]}],
        'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
        'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3'}],
        'bufferViews': [{'buffer': 0, 'byteLength': len(body)}],
        'buffers': [{'byteLength': len(body)}],
        **(extra or {}),
    }
    text = json.dumps(parts).encode()
    text += b' ' * (-len(text) % 4)
    chunks = struct.pack('<2I', len(text), 0x4E4F534A) + text
    chunks += struct.pack('<2I', len(body), 0x004E4942) + body
    return b'glTF' + struct.pack('<2I', 2, 12 + len(chunks)) + chunks
