"""E1.13.2 finite model only. State transitions never issue requests."""

from dataclasses import dataclass, replace
from typing import NamedTuple


class Binding(NamedTuple):
    target: str = "offline://isolated"
    region: str = "ap-southeast-2"
    case: str = "A01"
    approval: str = "synthetic-132"
    package: str = "8353366396f587fe076a154707d6fd35e43dcafd7851f9a93679e041d964ee51"
    version: str = "$LATEST"
    payload: bytes = b"[]"
    attempts: int = 1
    epoch: int = 0
    expires: int = 230
    fallback: int = 300


FIXED = Binding()


def exact(binding):
    return type(binding) is Binding and all(
        type(a) is type(b) and a == b for a, b in zip(binding, FIXED, strict=True)
    )


@dataclass(frozen=True)
class Gate:
    """One pre-existing item. Only the authority can compare and advance it."""

    phase: int = 0  # available, claimed, zero owed, consumed
    holder: int = -1
    stopped: bool = False


@dataclass(frozen=True)
class World:
    gate: Gate = Gate()
    # Per-process program counters. A lost acknowledgement kills this execution.
    pc: tuple[int, int] = (0, 0)
    requests: int = 0


def cas(gate, host, expected, binding=FIXED):
    if (
        not exact(binding)
        or type(host) is not int
        or host not in (0, 1)
        or type(expected) is not int
        or expected not in range(3)
        or gate.stopped
        or gate.phase != expected
        or gate.holder != (-1 if expected == 0 else host)
    ):
        return None
    return Gate(expected + 1, host)


def step(world, host, outcome):
    """A new process starts at zero. It cannot reconstruct a lost send right."""
    pc = list(world.pc)
    phase = pc[host]
    new = world
    if outcome == "restart":
        pc[host] = 0
    elif outcome == "crash":
        pc[host] = -1
    elif outcome == "stop":
        new = replace(world, gate=replace(world.gate, stopped=True))
    elif phase in range(3):
        advanced = cas(world.gate, host, phase)
        if advanced is None or outcome == "partition":
            pc[host] = -1
        elif outcome in ("ok", "lost_ack"):
            new = replace(world, gate=advanced)
            pc[host] = advanced.phase if outcome == "ok" else -1
    elif phase == 3:
        # Volatile continuation is destroyed even on an ambiguous result.
        pc[host] = -1
        if outcome in ("ok", "lost_ack") and world.gate == Gate(3, host):
            new = replace(world, requests=world.requests + 1)
    return replace(new, pc=tuple(pc))


def explore():
    """Exhaust reachable states for both hosts under the stated assumptions."""
    seen = {World()}
    todo = list(seen)
    edges = 0
    terminals = set()
    while todo:
        w = todo.pop()
        if w.requests not in (0, 1) or (w.requests and w.gate.phase != 3):
            raise AssertionError(w)
        if w.gate.phase == 3:
            terminals.add(w.requests)
        for host in (0, 1):
            for out in ("ok", "partition", "lost_ack", "crash", "restart", "stop"):
                n = step(w, host, out)
                edges += 1
                if n.gate.phase < w.gate.phase or (
                    w.gate.stopped and n.requests != w.requests
                ):
                    raise AssertionError((w, n))
                if n not in seen:
                    todo.append(n)
                    seen.add(n)
    return dict(
        states=len(seen), edges=edges, requests_after_consumption=sorted(terminals)
    )
