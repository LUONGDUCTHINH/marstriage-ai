"""E1.13.4. Virtual seconds, synthetic provider and independent receiver only."""

from dataclasses import dataclass, field

from admission import World, step
from recovery import Environment, Supervisor, guarded_step


@dataclass(frozen=True)
class Faults:
    mac_off: int = 999
    observer_off: int = 999
    receiver_off: int = 999
    partition: int = 999
    unreadable: frozenset = frozenset()
    missing_beats: frozenset = frozenset()
    missed_polls: frozenset = frozenset()
    lost_poll_receipts: frozenset = frozenset()
    late: tuple = ()
    pending: bool = False
    denied_until: int = -1
    lost_zero_ack: bool = False
    lost_send_ack: bool = False
    lost_restore_ack: bool = False
    lost_open_ack: bool = False
    no_fallback: bool = False
    drift: int = 999
    no_receipt: bool = False
    stale: int = 999


@dataclass
class Fixture(Environment):
    faults: Faults = Faults()
    now: int = 0
    trace: list = field(default_factory=list)
    uncertain: bool = False

    def record(self, event):
        self.trace.append((self.now, event))

    def emergency(self):
        # Fixed synthetic endpoint. No target or value accepted.
        if self.now <= self.faults.denied_until:
            self.record("ZERO_DENIED")
            self.uncertain = True
            return
        self.capacity = 0
        self.writes += 1
        self.uncertain |= self.faults.lost_zero_ack
        self.record("ZERO_UNKNOWN" if self.faults.lost_zero_ack else "ZERO_ACK")
        self.record("READBACK_ZERO" if self.readable else "READBACK_UNKNOWN")


@dataclass
class Run:
    env: Fixture
    monitor: Supervisor = field(default_factory=Supervisor)
    world: World = World()
    incident: bool = False
    result: str = "HOLD"
    response: str = "NONE"
    closed_at: int = -1
    last_poll: int = -1
    last_receipt: int = -1
    started: bool = False

    def stop(self, reason):
        if not self.incident:
            self.env.record(reason)
            self.env.record("ESCALATE")
        self.incident = True
        self.monitor.incident = True
        self.monitor.ready = False
        if self.env.now < self.env.faults.partition:
            self.world = step(self.world, 0, "stop")

    def poll(self):
        e, s = self.env, self.monitor
        t, f = e.now, e.faults
        self.last_poll = t
        e.record("POLL")
        if t < f.receiver_off and t not in f.lost_poll_receipts:
            self.last_receipt = t
        else:
            self.stop("POLL_UNCONFIRMED")
        if t >= f.partition or t >= f.mac_off or e.uncertain:
            self.stop("CONTROL_LOST")
        if t % 60 == 0 and t < 600 and t not in f.missing_beats and t < f.receiver_off:
            s.receiver.receive(t, t, t // 60 + 1)
            e.record("BEAT")
        if t >= f.receiver_off or (t % 60 == 0 and t in f.missing_beats):
            self.stop("NO_BEAT_ACK")
        # Recovery remains independent of the ledger and host session.
        s.sample(
            e,
            t,
            pair_span=7 if t == f.stale else 0,
            authorized_open=self.world.gate.phase in (2, 3)
            and self.world.gate.holder == 0,
            receipt=self.closed_at >= 0 and not f.no_receipt,
        )
        if s.incident:
            self.stop("ANOMALY")
        if self.incident:
            return
        if t == 30:
            for _ in range(2):
                self.world = guarded_step(self.world, 0, "ok", s, e, t)
            if self.world.gate.phase != 2 or not s.may_proceed(e, t):
                self.stop("NO_PERMIT")
                return
            # Simulate the controller effect, never an action of the observer.
            e.capacity = 1
            e.record("MOCK_OPEN")
            if f.lost_open_ack:
                e.uncertain = True
                self.stop("OPEN_UNKNOWN")
                e.emergency()
        elif t == 45:
            for outcome in ("ok", "lost_ack" if f.lost_send_ack else "ok"):
                self.world = guarded_step(self.world, 0, outcome, s, e, t)
            if self.world.requests != 1 or f.lost_send_ack:
                self.response = "UNKNOWN"
                self.stop("SEND_UNKNOWN")
                e.emergency()
                return
            self.response = "MOCK_ACK"
            e.record("MOCK_SENT")
        elif t == 60:
            e.emergency()
            if e.uncertain or e.capacity != 0:
                self.stop("ZERO_UNCONFIRMED")
        elif t == 75:
            if not s.closed_seen or e.capacity != 0 or e.outstanding:
                self.stop("NO_CLOSURE")
                return
            self.closed_at = t
            e.record("CLOSED_OBSERVED")
        elif t == 90:
            if self.closed_at != 75 or f.no_receipt or e.capacity != 0 or e.outstanding:
                self.stop("NO_RECEIPT")
                return
            e.schedule = "disabled"
            e.record("MOCK_RESTORE")
            if f.lost_restore_ack:
                e.uncertain = True
                self.stop("RESTORE_UNKNOWN")

    def execute(self):
        if self.started:
            raise RuntimeError("No replay")
        self.started = True
        e, s = self.env, self.monitor
        f = e.faults
        e.outstanding = f.pending
        for t in range(601):
            e.now = t
            e.readable = t not in f.unreadable
            if t == f.drift:
                e.schedule = "wrong-target"
            if t == 300 and e.schedule == "armed-zero" and not f.no_fallback:
                e.record("FALLBACK")
                e.emergency()
            if t in f.late:
                e.late_effect()
                e.record("LATE_EFFECT")
            if t < f.observer_off and t % 15 == 0 and t not in f.missed_polls:
                self.poll()
            # Separate virtual clock. Does not rely on a successful workflow tick.
            if t < f.receiver_off:
                s.receiver.tick(t)
                if (
                    s.receiver.alarm
                    or t - self.last_receipt > 15
                    or (t == 600 and self.last_receipt != t)
                ):
                    self.stop("WATCHDOG")
                    if t % 15 == 0 or t - self.last_receipt == 16:
                        if not e.readable or e.capacity != 0:
                            e.emergency()
            if t == 600:
                if (
                    self.last_poll == t
                    and t < f.receiver_off
                    and t not in f.missing_beats
                    and not self.incident
                    and s.restored
                    and not e.uncertain
                    and not e.outstanding
                    and e.capacity == 0
                    and e.schedule == "disabled"
                    and self.world.requests == 1
                    and self.world.gate.phase == 3
                ):
                    s.receiver.receive(t, t, 11, final=True)
                    if s.receiver.final and not s.receiver.alarm:
                        e.record("FINAL_RECEIVED")
                        self.result = "CLOSED_MOCK"
                        return self
                if t >= f.receiver_off and t >= f.observer_off:
                    self.result = "UNOBSERVED_HOLD"
                    return self
                self.stop("NO_FINAL")
                self.result = "INCIDENT_HOLD"
        return self


def simulate(faults=Faults()):
    return Run(Fixture(faults=faults)).execute()
