"""Virtual-time managed observation and recovery. No timers or service adapters."""

from dataclasses import dataclass, field

from admission import FIXED, exact, step


@dataclass
class Receiver:
    # 'authentic' is a fixture assertion, not an authentication mechanism.
    last: int = -1
    sequence: int = 0
    alarm: bool = False
    clock: int = -1
    final: bool = False

    def tick(self, now):
        if (
            type(now) is not int
            or now < 0
            or now < self.clock
            or (now > 610 and not self.final)
            or (
                not self.final
                and (now > 15 if self.last < 0 else now - self.last > 100)
            )
        ):
            self.alarm = True

        elif not self.alarm:
            self.clock = now

    def receive(
        self, now, issued, sequence, binding=FIXED, authentic=True, final=False
    ):
        self.tick(now)
        if (
            self.alarm
            or self.final
            or authentic is not True
            or type(final) is not bool
            or not exact(binding)
            or type(issued) is not int
            or type(sequence) is not int
            or sequence != self.sequence + 1
            or not 1 <= sequence <= 11
            or final != (sequence == 11)
            or (final and issued != 600)
            or not self.last < issued <= now
            or now - issued > 10
        ):
            self.alarm = True
            return
        self.final = final
        self.last = issued
        self.sequence = sequence


@dataclass
class Environment:
    """The provider is separate from the admission item. It never checks its epoch."""

    capacity: int | None = 0
    schedule: str = "armed-zero"
    can_zero: bool = True
    independent_response: bool = True
    writer_clear: bool = True
    outstanding: bool = False
    readable: bool = True
    writes: int = 0

    def late_effect(self):
        self.capacity = 1
        self.outstanding = False

    def emergency(self):
        if self.independent_response is True and self.can_zero is True:
            self.capacity = 0
            self.writes += 1


@dataclass
class Supervisor:
    receiver: Receiver = field(default_factory=Receiver)
    passive: bool = False
    ready: bool = False
    incident: bool = False
    observed: int = -1
    closed_seen: bool = False
    one_seen: bool = False
    restored: bool = False
    samples: int = 0

    def sample(self, env, now, *, pair_span=0, receipt=False, authorized_open=False):
        self.samples += 1
        self.receiver.tick(now)
        valid_time = (
            type(now) is int
            and 0 <= now <= 600
            and now > self.observed
            and (now <= 15 if self.observed < 0 else now - self.observed <= 15)
            and type(pair_span) is int
            and 0 <= pair_span <= 6
        )
        valid_read = (
            env.readable is True
            and type(env.capacity) is int
            and env.capacity in (0, 1)
        )
        anomaly = (
            not valid_time
            or not valid_read
            or self.receiver.alarm
            or self.receiver.last < 0
            or env.writer_clear is not True
            or env.outstanding is not False
            or env.independent_response is not True
            or env.can_zero is not True
        )
        if self.passive:
            # Passive validation never enables recovery, sends a request or writes zero.
            self.incident |= anomaly or env.schedule != "disabled" or env.capacity != 0
            self.observed = now
            return
        if not anomaly:
            if env.schedule == "disabled":
                # Receipt means independently attributed closure, with no unresolved writes.
                anomaly = (
                    not (self.ready or self.restored)
                    or env.capacity != 0
                    or not self.closed_seen
                    or (not self.restored and (receipt is not True or now > 210))
                )
                if not anomaly and not self.incident:
                    self.restored = True
            elif env.schedule != "armed-zero" or self.restored or now >= 210:
                anomaly = True
            if env.capacity == 1:
                anomaly |= (
                    not self.ready
                    or not 30 <= now < 120
                    or self.closed_seen
                    or authorized_open is not True
                )
                self.one_seen = True
            elif self.one_seen or receipt is True:
                self.closed_seen = True
        self.observed = now
        self.incident |= anomaly
        self.ready = not self.incident and not self.restored
        if self.incident:
            # Never rely on admission-store access to make a zero-only request.
            if not valid_read or env.capacity != 0:
                env.emergency()

    def may_proceed(self, env, now, session_end=600, *, expected=0):
        self.receiver.tick(now)
        return (
            not self.passive
            and self.ready
            and not self.incident
            and not self.receiver.alarm
            and type(now) is int
            and 30 <= now < 120
            and 0 <= now - self.observed <= 10
            and type(session_end) is int
            and min(285, session_end) - now >= 60
            and FIXED.fallback - now >= 90
            and env.schedule == "armed-zero"
            and type(env.capacity) is int
            and env.capacity == expected
            and (expected == 1 or not self.one_seen)
            and env.readable is True
            and env.writer_clear is True
            and env.outstanding is False
            and env.independent_response is True
            and env.can_zero is True
            and not self.closed_seen
        )

    def dispatch_allowed(self, env, now, session_end=600):
        # Models a second independent read at the send boundary.
        return (
            self.may_proceed(env, now, session_end, expected=1)
            and self.one_seen
            and not self.closed_seen
        )


def guarded_step(world, host, outcome, supervisor, env, now):
    """Joint model. A failed safety check burns the path, never a new claim."""
    phase = world.pc[host]
    if outcome in ("ok", "lost_ack") and phase >= 0:
        permitted = (
            supervisor.dispatch_allowed if phase >= 2 else supervisor.may_proceed
        )
        if not permitted(env, now):
            return step(world, host, "stop")
    return step(world, host, outcome)
