"""
RØDECaster Linux Companion - ValueTree State Model.
Implements the hierarchical juce::ValueTree node structure, synchronization opcodes,
and tree traversal utilities.
MIT License - Independent clean-room implementation.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Optional

from rodecaster.core.binary import JuceBinaryReader, JuceBinaryWriter


class SyncOpcode(enum.IntEnum):
    """juce::ValueTreeSynchroniser stream opcodes."""
    PROPERTY_CHANGED = 0x01
    FULL_SYNC = 0x02
    CHILD_ADDED = 0x03
    CHILD_REMOVED = 0x04
    CHILD_ORDER_CHANGED = 0x05
    PROPERTY_REMOVED = 0x06


@dataclass
class ValueTree:
    """
    Represents an in-memory node in the RØDECaster's SyncTree state hierarchy.
    """
    type_name: str
    props: dict[str, Any] = field(default_factory=dict)
    prop_types: dict[str, int] = field(default_factory=dict)
    children: list["ValueTree"] = field(default_factory=list)

    @classmethod
    def from_reader(cls, reader: JuceBinaryReader) -> "ValueTree":
        """Recursively deserialize a ValueTree node from a JUCE binary stream."""
        type_name = reader.read_cstring()
        num_props = reader.read_compressed_int()

        props: dict[str, Any] = {}
        prop_types: dict[str, int] = {}
        for _ in range(num_props):
            key = reader.read_cstring()
            tag, val = reader.read_var()
            props[key] = val
            prop_types[key] = tag

        num_children = reader.read_compressed_int()
        children = [cls.from_reader(reader) for _ in range(num_children)]
        return cls(type_name=type_name, props=props, prop_types=prop_types, children=children)

    def write_to(self, writer: JuceBinaryWriter) -> None:
        """Recursively serialize this ValueTree node to a JUCE binary stream."""
        writer.write_cstring(self.type_name)
        writer.write_compressed_int(len(self.props))
        for key, val in self.props.items():
            writer.write_cstring(key)
            writer.write_var(val, self.prop_types.get(key))
        writer.write_compressed_int(len(self.children))
        for child in self.children:
            child.write_to(writer)

    def resolve_path(self, path: list[int]) -> Optional["ValueTree"]:
        """
        Navigate down the tree following zero-based child indices.
        Returns the target node or None if the path is invalid.
        """
        node: ValueTree = self
        for idx in path:
            if idx < 0 or idx >= len(node.children):
                return None
            node = node.children[idx]
        return node

    def find_all(
        self, type_name: str, _path: Optional[list[int]] = None
    ) -> list[tuple[list[int], "ValueTree"]]:
        """
        Find all nodes with matching type_name anywhere in the tree.
        Returns a list of (path, node) tuples.
        """
        cur_path = [] if _path is None else _path
        matches: list[tuple[list[int], ValueTree]] = []
        if self.type_name == type_name:
            matches.append((cur_path, self))
        for idx, child in enumerate(self.children):
            matches.extend(child.find_all(type_name, cur_path + [idx]))
        return matches

    def find_first(
        self, type_name: str, _path: Optional[list[int]] = None
    ) -> Optional[tuple[list[int], "ValueTree"]]:
        """
        Find the first node with matching type_name in depth-first order.
        Returns (path, node) or None.
        """
        cur_path = [] if _path is None else _path
        if self.type_name == type_name:
            return (cur_path, self)
        for idx, child in enumerate(self.children):
            res = child.find_first(type_name, cur_path + [idx])
            if res is not None:
                return res
        return None

    def to_dict(self) -> dict[str, Any]:
        """
        Convert this node and all descendants to a pure JSON-serializable dictionary.
        Handles byte arrays, integers, floats, strings, and booleans.
        """
        serializable_props: dict[str, Any] = {}
        for k, v in self.props.items():
            if isinstance(v, (bytes, bytearray)):
                serializable_props[k] = f"<hex {v.hex()}>"
            else:
                serializable_props[k] = v

        return {
            "type": self.type_name,
            "properties": serializable_props,
            "children": [c.to_dict() for c in self.children],
        }
