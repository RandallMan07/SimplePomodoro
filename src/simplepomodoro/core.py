"""Timer and planner logic; independent of GTK and real-time waits."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import math
import re
import time

MIN_PLAN_MINUTES = 2
MAX_PLAN_MINUTES = 24 * 60


@dataclass(frozen=True)
class Config:
    work_minutes: int = 50
    rest_minutes: int = 10
    repetitions: int = 2

    def __post_init__(self):
        if not 1 <= self.work_minutes <= 180:
            raise ValueError("Work must be between 1 and 180 minutes.")
        if not 1 <= self.rest_minutes <= 60:
            raise ValueError("Rest must be between 1 and 60 minutes.")
        if not 1 <= self.repetitions <= 12:
            raise ValueError("Choose between 1 and 12 repetitions.")

    @property
    def total_minutes(self):
        return (self.work_minutes + self.rest_minutes) * self.repetitions


def propose(available_minutes):
    """Fit complete work/rest pairs; prefer 50/10 and little unused time."""
    if not MIN_PLAN_MINUTES <= available_minutes <= MAX_PLAN_MINUTES:
        raise ValueError("Available time must be between 2 and 1440 minutes.")
    candidates = []
    for work in range(1, 61):
        for rest in range(1, 21):
            if rest > work or not 0.1 <= rest / work <= 0.35:
                continue
            for repetitions in range(1, 13):
                config = Config(work, rest, repetitions)
                unused = available_minutes - config.total_minutes
                if unused < 0:
                    continue
                score = (4 * unused / available_minutes
                         + abs(work - 50) / 50
                         + 2 * abs(rest / work - 0.2)
                         + (0.06 if work % 5 else 0))
                candidates.append((score, unused, -work, config))
    if not candidates:
        return Config(available_minutes - 1, 1, 1)
    return min(candidates, key=lambda item: item[:3])[3]


@dataclass(frozen=True)
class FinishPlan:
    config: Config
    planned_at: datetime
    finish_by: datetime
    estimated_finish: datetime
    spare_minutes: int


def propose_until(clock_text, now_seconds=None):
    """Fit a plan before a local clock time using whole elapsed minutes."""
    match = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})", clock_text.strip())
    if match is None or int(match[1]) > 23 or int(match[2]) > 59:
        raise ValueError("Enter a 24-hour time such as 21:00.")
    hour, minute = map(int, match.groups())
    now_seconds = time.time() if now_seconds is None else now_seconds
    now = datetime.fromtimestamp(now_seconds)
    finish_by = now.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
    if (hour, minute) < (now.hour, now.minute):
        finish_by += timedelta(days=1)

    # A clock change can skip a local time or make it occur twice. Use the
    # first occurrence at or after now and measure the budget in elapsed time.
    candidates = (finish_by.replace(fold=fold).timestamp() for fold in (0, 1))
    finish_times = [instant for instant in candidates if datetime.fromtimestamp(instant) == finish_by]
    if not finish_times:
        raise ValueError("That time is skipped by a clock change. Choose another finish time.")
    finish_seconds = min((instant for instant in finish_times if instant >= now_seconds), default=now_seconds)
    available_seconds = finish_seconds - now_seconds
    if available_seconds < MIN_PLAN_MINUTES * 60:
        raise ValueError("Allow at least two minutes for a focus block and a break.")
    if available_seconds > MAX_PLAN_MINUTES * 60:
        raise ValueError("Choose a finish time within the next 24 hours.")
    available_minutes = int(available_seconds // 60)
    config = propose(available_minutes)
    return FinishPlan(
        config,
        now,
        datetime.fromtimestamp(finish_seconds),
        datetime.fromtimestamp(now_seconds + config.total_minutes * 60),
        available_minutes - config.total_minutes,
    )


class Timer:
    def __init__(self, config=Config(), warning_seconds=7, clock=time.monotonic):
        self.clock = clock
        self.configure(config, warning_seconds)

    def configure(self, config, warning_seconds):
        self.config = config
        self.warning_seconds = max(0, min(60, warning_seconds))
        self.reset()

    def reset(self):
        self.index = 0
        self.running = False
        self.finished = False
        self.warned = False
        self.remaining = self.duration
        self.deadline = None

    @property
    def is_work(self):
        return self.index % 2 == 0

    @property
    def duration(self):
        return (self.config.work_minutes if self.is_work else self.config.rest_minutes) * 60

    @property
    def repetition(self):
        return min(self.index // 2 + 1, self.config.repetitions)

    @property
    def progress(self):
        return max(0.0, min(1.0, self.remaining / self.duration))

    @property
    def seconds_left(self):
        return max(0, math.ceil(self.remaining))

    def start(self):
        if self.finished or self.running:
            return
        self.deadline = self.clock() + self.remaining
        self.running = True

    def pause(self):
        events = self.tick()
        self.running = False
        return events

    def tick(self):
        if not self.running:
            return []
        now = self.clock()
        events = []
        # Advance from the original deadline so delayed callbacks never add time.
        while now >= self.deadline:
            self.index += 1
            self.warned = False
            if self.index >= self.config.repetitions * 2:
                self.index -= 1
                self.remaining = 0
                self.running = False
                self.finished = True
                return ["complete"]
            self.deadline += self.duration
            events.append("phase")
        self.remaining = self.deadline - now
        if self.warning_seconds and self.remaining <= self.warning_seconds and not self.warned:
            self.warned = True
            events.append("warning")
        return events
