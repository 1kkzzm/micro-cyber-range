"""Resource accounting shared by validation and the Docker runtime."""

from decimal import Decimal

from .schema import Node, NodeKind, Resources, VmSpec

VM_OVERHEAD = "128m"


def memory_to_bytes(value: str) -> int:
    return int(Decimal(value[:-1]) * {"k": 1024, "m": 1024**2, "g": 1024**3}[value[-1].lower()])


def effective_memory(node: Node, resources: Resources) -> int:
    limit = memory_to_bytes(resources.memory)
    if node.kind == NodeKind.VM:
        guest = memory_to_bytes((node.vm or VmSpec()).memory)
        limit = max(limit, guest + memory_to_bytes(VM_OVERHEAD))
    return limit
