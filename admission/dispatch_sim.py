"""Small deterministic model for paired dispatch interventions."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace
from math import ceil
import random


@dataclass(frozen=True)
class Request:
    arrival: int
    prompt: int
    output: int
    prefix: int


@dataclass(frozen=True)
class Config:
    budget: int = 8
    slots: int = 8
    kv: int = 32
    reuse: bool = True
    variable_step: bool = False


@dataclass
class Active:
    computed: int = 0
    emitted: int = 0
    private: int = 0
    prefix_pinned: bool = False


@dataclass
class Record:
    dispatch: int | None = None
    first: int | None = None
    finish: int | None = None
    emitted: int = 0


@dataclass(frozen=True)
class Decision:
    step: int
    older: int
    shorter: int
    difference: int
    residual: int
    slots: int
    kv_live: int
    hit_gap: int


@dataclass(frozen=True)
class Step:
    work: int = 0
    preemptions: int = 0
    hits: int = 0
    pressure: int = 0


def workload(seed: int, rate: float, end: int, pattern: str) -> tuple[Request, ...]:
    clock = random.Random(seed)
    marks = random.Random(seed ^ 0x799CEBE5)
    requests = []
    arrival = 0
    while arrival < end:
        # Generate homogeneous candidates, then thin using calendar-time intensity.
        maximum = 1.75 if pattern == "bursty" else 1
        arrival += clock.expovariate(rate * maximum)
        if pattern == "bursty":
            multiplier = 1.75 if int(arrival) % 32 < 16 else 0.25
            if clock.random() > multiplier / maximum:
                continue
        if arrival >= end:
            break
        prompt = marks.choice((2, 3)) if marks.random() < 0.70 else marks.choice((7, 10))
        output = marks.choice((3, 6)) if marks.random() < 0.70 else marks.choice((16, 24))
        prefix = marks.choices(range(64), weights=[1 / k for k in range(1, 65)])[0]
        requests.append(Request(ceil(arrival), prompt, output, prefix))
    return tuple(requests)


class Simulation:
    """Dispatch prefill chunks and individual decode tokens subject to KV capacity."""

    def __init__(self, requests: tuple[Request, ...], config: Config):
        if any(r.prompt + ceil(r.output / 4) > config.kv for r in requests):
            raise ValueError("Every request must fit in isolation")
        self.requests = requests
        self.config = config
        self.now = 0
        self.arrival_cursor = 0
        self.waiting: dict[int, None] = {}
        self.active: dict[int, Active] = {}
        self.records = [Record() for _ in requests]
        # The ordered map contains single-block cached prefixes and their active references.
        self.prefixes: OrderedDict[int, int] = OrderedDict()
        self.private = 0
        self.history: list[tuple[int, Step]] = []

    def fork(self) -> Simulation:
        child = Simulation(self.requests, self.config)
        child.now = self.now
        child.arrival_cursor = self.arrival_cursor
        child.waiting = self.waiting.copy()
        child.active = {rid: replace(state) for rid, state in self.active.items()}
        child.records = [replace(record) for record in self.records]
        child.prefixes = self.prefixes.copy()
        child.private = self.private
        return child

    def free(self) -> int:
        return self.config.kv - self.private - sum(refs > 0 for refs in self.prefixes.values())

    def allocate(self) -> bool:
        if self.free() == 0:
            return False
        if self.private + len(self.prefixes) == self.config.kv:
            evicted = next(prefix for prefix, refs in self.prefixes.items() if refs == 0)
            del self.prefixes[evicted]
        self.private += 1
        return True

    def pin(self, prefix: int) -> bool:
        if prefix not in self.prefixes:
            if not self.allocate():
                return False
            self.private -= 1
            self.prefixes[prefix] = 0
        elif self.prefixes[prefix] == 0 and self.free() == 0:
            return False
        self.prefixes[prefix] += 1
        self.prefixes.move_to_end(prefix)
        return True

    def release(self, rid: int) -> None:
        state = self.active.pop(rid)
        self.private -= state.private
        if state.prefix_pinned:
            prefix = self.requests[rid].prefix
            self.prefixes[prefix] -= 1
            self.prefixes.move_to_end(prefix)

    def remaining(self, rid: int) -> int:
        request = self.requests[rid]
        hit = self.config.reuse and request.prefix in self.prefixes
        return request.prompt + ceil(self.records[rid].emitted / 4) - hit

    def can_admit(self, rid: int) -> bool:
        prefix = self.requests[rid].prefix
        existing = self.prefixes.get(prefix, 0) if self.config.reuse else 0
        # Every supported prompt has at least one uncached chunk.
        needs = (existing == 0) + (self.config.reuse and prefix in self.prefixes)
        return self.free() >= needs

    def prefill(self, rid: int, work: int) -> int:
        request, state = self.requests[rid], self.active[rid]
        limit = request.prompt + ceil(state.emitted / 4)
        consumed = 0
        if self.config.reuse and state.computed == 0 and work:
            if not self.pin(request.prefix):
                return 0
            state.computed = 1
            state.prefix_pinned = True
            consumed = 1
        while state.computed < limit and consumed < work and self.allocate():
            state.computed += 1
            state.private += 1
            consumed += 1
        return consumed

    def step(self, *, policy: str = "fcfs", promote: int | None = None,
             observe: bool = False) -> Decision | None:
        while self.arrival_cursor < len(self.requests):
            if self.requests[self.arrival_cursor].arrival > self.now:
                break
            self.waiting[self.arrival_cursor] = None
            self.arrival_cursor += 1

        budget = self.config.budget
        finished, first_tokens = [], []
        prefills = []
        decode_work = pressure = hits = preemptions = max_context = 0
        for rid, state in self.active.items():
            request = self.requests[rid]
            if state.computed < request.prompt + ceil(state.emitted / 4):
                prefills.append(rid)
                continue
            if budget == 0:
                break
            if state.emitted % 4 == 0:
                if not self.allocate():
                    pressure += 1
                    continue
                state.private += 1
                state.computed += 1
            state.emitted += 1
            self.records[rid].emitted = state.emitted
            if state.emitted == 1:
                first_tokens.append(rid)
            if state.emitted == request.output:
                finished.append(rid)
            max_context = max(max_context, state.computed)
            budget -= 1
            decode_work += 1

        for rid in prefills:
            if budget == 0:
                break
            grant = self.prefill(rid, budget)
            if grant == 0:
                pressure += 1
            budget -= grant
            if grant:
                max_context = max(max_context, self.active[rid].computed)

        order = list(self.waiting)
        if policy == "locality":
            order.sort(key=lambda rid: (not (self.config.reuse and
                                            self.requests[rid].prefix in self.prefixes), rid))

        decision = None
        slots = self.config.slots - len(self.active)
        if observe and slots and budget and len(order) > 1:
            older, shorter = order[:2]
            difference = self.remaining(older) - self.remaining(shorter)
            if (self.records[older].dispatch is None and self.records[shorter].dispatch is None
                    and older < shorter and difference > 0
                    and self.can_admit(older) and self.can_admit(shorter)):
                older_hit = self.config.reuse and self.requests[older].prefix in self.prefixes
                shorter_hit = self.config.reuse and self.requests[shorter].prefix in self.prefixes
                decision = Decision(self.now, older, shorter, difference, budget, slots,
                                    self.config.kv - self.free(), int(shorter_hit) - int(older_hit))

        if promote is not None:
            if len(order) < 2 or order[1] != promote:
                raise RuntimeError("Intervention counterpart is not second in the queue")
            order[0], order[1] = order[1], order[0]

        for rid in order:
            if not budget or len(self.active) == self.config.slots:
                break
            if not self.can_admit(rid):
                pressure += 1
                break
            del self.waiting[rid]
            record = self.records[rid]
            if record.dispatch is None:
                record.dispatch = self.now
            state = self.active[rid] = Active(emitted=record.emitted)
            request = self.requests[rid]
            if self.config.reuse and request.prefix in self.prefixes:
                if not self.pin(request.prefix):
                    raise RuntimeError("Admitted prefix must fit")
                state.computed = 1
                state.prefix_pinned = True
                hits += 1
            grant = self.prefill(rid, budget)
            if grant == 0:
                raise RuntimeError("Feasible admission must do positive work")
            budget -= grant
            max_context = max(max_context, state.computed)

        work = self.config.budget - budget
        duration = 1
        if self.config.variable_step and work:
            # A synthetic timing sensitivity. Calendar arrivals are never rescaled per arm.
            duration += int(work >= 6) + int(decode_work >= 3 and max_context >= 9)
        if work == 0 and self.active:
            if len(self.active) < 2:
                raise RuntimeError("Isolated active request cannot advance")
            victim = next(reversed(self.active))
            self.release(victim)
            self.waiting[victim] = None
            self.waiting = dict.fromkeys(sorted(self.waiting))
            preemptions = 1

        for rid in first_tokens:
            self.records[rid].first = self.now + duration
        for rid in finished:
            self.records[rid].finish = self.now + duration
            self.release(rid)
        self.history.append((self.now, Step(work, preemptions, hits, pressure)))
        self.now += duration
        return decision

    def has_work(self) -> bool:
        return bool(self.arrival_cursor < len(self.requests) or self.waiting or self.active)

    def drain(self, policy: str) -> None:
        deadline = self.now + 100 * len(self.requests)
        while self.has_work():
            self.step(policy=policy)
            if self.now > deadline:
                raise RuntimeError("Model did not drain")
