# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-safe queue summaries; estimates describe time until start, not completion."""
import math
from datetime import timedelta
from statistics import median, quantiles

from sqlalchemy import select

from .models import Job, Worker, utcnow


def _runtime(job):
    start = job.started_at
    if start and job.imported_at:
        start = max(start, job.imported_at)
    return start


def _rates(db, model, speakers, now):
    # Keep the sample bounded and recent. Separate model and speaker recognition;
    # exclude download time and very short clips dominated by model startup.
    rows = db.execute(select(Job.duration_seconds, Job.started_at, Job.imported_at, Job.finished_at)
        .where(Job.status == "completed", Job.model == model, (Job.speakers != "none") == speakers,
               Job.owner_id.is_not(None), Job.duration_seconds >= 30,
               Job.started_at.is_not(None), Job.finished_at >= now - timedelta(days=30),
               Job.finished_at <= now)
        .order_by(Job.finished_at.desc(), Job.id).limit(30)).all()
    ratios = []
    for row in rows:
        elapsed = (row.finished_at - _runtime(row)).total_seconds()
        if elapsed > 0 and math.isfinite(row.duration_seconds):
            ratios.append(elapsed / row.duration_seconds)
    if len(ratios) < 3:
        return None
    middle = median(ratios)
    lower, _, upper = quantiles(ratios, n=4, method="inclusive")
    # A deliberately broad heuristic range, not a statistical confidence interval.
    return min(lower, middle * .7), max(upper, middle * 1.5)


def _duration(job, rates):
    rate = rates.get((job.model, job.speakers != "none"))
    if not rate or not math.isfinite(job.duration_seconds) or job.duration_seconds <= 0:
        return None
    # Unknown Microsoft 365 download time must not become a zero-minute estimate.
    if job.status in {"importing", "cancelling"}:
        return None
    return tuple(job.duration_seconds * value for value in rate)


def _label(lower, upper):
    if upper < 60:
        return "Start in Kürze"
    low, high = max(1, math.floor(lower / 60)), max(1, math.ceil(upper / 60))
    if high >= 120:
        low, high = max(1, math.floor(low / 60)), math.ceil(high / 60)
        unit = "Std."
    else:
        unit = "Min."
    value = str(high) if low == high else f"{low}–{high}"
    return f"Start in ca. {value} {unit}"


def _summary(position, state="unknown", wait=None):
    labels = {
        "unknown": "Startzeit noch nicht schätzbar",
        "worker_unavailable": "Startzeit offen · Verarbeitung nicht bereit",
        "import_pending": "Startzeit nach Dateiimport schätzbar",
    }
    lower, upper = (math.floor(wait[0]), math.ceil(wait[1])) if wait else (None, None)
    return dict(position=position, estimate_state=state,
                wait_min_seconds=lower, wait_max_seconds=upper,
                wait_label=_label(lower, upper) if wait else labels[state])


def queue_status(sessions, jobs, *, now=None):
    """Summarize only already-authorized jobs; never return other users' metadata.

    Position is one-based among claimable waiting jobs, excluding running jobs and
    MCP downloads. Those downloads can later rejoin in their original creation order.
    One database snapshot calculation is shared by all visible jobs on a list page.
    """
    requested = {job.id: job for job in jobs if job.status == "queued"}
    if not requested:
        return {}
    result = {identity: _summary(None, "import_pending") for identity, job in requested.items()
              if job.remote_url_ciphertext is not None}
    wanted = set(requested) - set(result)
    if not wanted:
        return result
    now = now or utcnow()
    with sessions() as db:
        # Select only scheduling metadata; no filenames, owners, tokens or transcripts.
        rows = db.execute(select(Job.id, Job.status, Job.created_at, Job.model, Job.speakers,
                                 Job.duration_seconds, Job.started_at, Job.imported_at, Job.heartbeat_at)
            .where(Job.owner_id.is_not(None), Job.remote_url_ciphertext.is_(None),
                   Job.status.in_(["queued", "running", "importing", "cancelling"]))
            .order_by(Job.created_at, Job.id)).all()
        waiting = [row for row in rows if row.status == "queued"]
        positions = {row.id: i + 1 for i, row in enumerate(waiting)}
        wanted &= positions.keys()
        if not wanted:
            return result  # A worker may already have claimed the requested job.
        waiting = waiting[:max(positions[identity] for identity in wanted)]
        busy = [row for row in rows if row.status != "queued"]
        workers = db.scalars(select(Worker.id).where(Worker.state == "ready",
            Worker.heartbeat_at > now - timedelta(seconds=60))).all()
        if not workers or len(busy) > len(workers) or any(
                not row.heartbeat_at or row.heartbeat_at <= now - timedelta(seconds=60) for row in busy):
            result.update({identity: _summary(positions[identity], "worker_unavailable") for identity in wanted})
            return result
        keys = {(row.model, row.speakers != "none") for row in [*busy, *waiting]}
        rates = {key: _rates(db, *key, now) for key in keys}

    slots = []
    for row in busy:
        duration, start = _duration(row, rates), _runtime(row)
        elapsed = max(0, (now - start).total_seconds()) if start else None
        # An overrun is unknown, never a reassuring zero-minute countdown.
        slots.append(tuple(max(0, value - elapsed) for value in duration)
                     if duration and elapsed is not None and duration[1] > elapsed else None)
    slots.extend([(0, 0)] * (len(workers) - len(busy)))
    for row in waiting:
        free = next((i for i, slot in enumerate(slots) if slot == (0, 0)), None)
        if free is not None:
            index, wait = free, (0, 0)
        elif any(slot is None for slot in slots):
            # Do not invent a duration for an unknown predecessor. Idle workers
            # above can still start immediately even while another one is busy.
            index, wait = None, None
        else:
            index = min(range(len(slots)), key=lambda i: sum(slots[i]))
            wait = slots[index]
        if row.id in wanted:
            result[row.id] = _summary(positions[row.id], "estimated" if wait is not None else "unknown", wait)
        if index is not None:
            duration = _duration(row, rates)
            slots[index] = tuple(a + b for a, b in zip(wait, duration)) if duration else None
    return result
