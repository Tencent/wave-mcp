"""Result-size control for value queries.

A waveform window can hold millions of changes; an agent asking for "the values
here" must not have its context blown by the answer, and must not be handed a
silently truncated prefix that looks like the whole story either.

``limit`` is therefore a *target size*, and overflow is handled by evenly
downsampling the timeline rather than cutting it at the front. The reply always
states what happened (``sampled``, ``sample_rate``, ``total_available``) because
the parameter name alone cannot: "limit" reads like truncation everywhere else
in the world, so the behaviour is reported rather than implied.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from .. import timeutil

#: Fallback target when the caller does not pass one. Large enough for a real
#: timeline, small enough to survive an LLM context window.
DEFAULT_LIMIT = 1000

#: Hard ceiling on rows pulled out of the engine for one query, independent of
#: ``limit``: this bounds the work, while ``limit`` bounds the reply.
MAX_SCAN = 2_000_000


def resolve_limit(limit: Optional[int]) -> int:
    """Normalize a caller-supplied ``limit`` into a usable target size."""
    if limit is None:
        return DEFAULT_LIMIT
    try:
        n = int(limit)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(1, n)


def sample_indices(total: int, limit: int) -> Sequence[int]:
    """Ordinals kept by uniform downsampling, without building all rows."""
    if total <= limit:
        return range(total)
    if limit == 1:
        return [0]
    step = (total - 1) / (limit - 1)
    return sorted({min(int(round(i * step)), total - 1)
                   for i in range(limit)})


def downsample(rows: List[Any], limit: int,
               timescale_exp: Optional[int] = None) -> Dict[str, Any]:
    """Reduce ``rows`` to at most ``limit`` entries, evenly spread.

    The first and last rows are always kept: they carry the values held at the
    window boundaries, which is what a caller needs to orient itself. Interior
    rows are picked on an even stride so the shape of the timeline survives.

    Returns a dict with the (possibly reduced) rows plus honest bookkeeping. The
    bookkeeping keys are only present when something was actually dropped, so an
    unsampled reply stays clean.

    ``resume_from`` is the time of the *second* kept row, i.e. the start of the
    first interval whose detail was dropped. Passing it back as ``start`` with
    the same limit walks the timeline at full resolution instead of re-sampling
    the same coarse view, which is what "give me the rest" has to mean when the
    reply was thinned rather than truncated. The name says the usage: it is a
    resume point that overlaps the first kept interval, not a pagination cursor
    pointing past the returned rows.
    """
    if len(rows) <= limit:
        return {"values": rows, "count": len(rows)}
    kept = [rows[i] for i in sample_indices(len(rows), limit)]
    return sampled_result(kept, len(rows), timescale_exp)


def sampled_result(rows: List[Any], total: int,
                   timescale_exp: Optional[int] = None) -> Dict[str, Any]:
    """Attach the same bookkeeping to rows selected during a streaming scan."""
    if total == len(rows):
        return {"values": rows, "count": total}
    out = {
        "values": rows,
        "count": len(rows),
        "sampled": True,
        "sample_rate": round(len(rows) / total, 6),
        "total_available": total,
        "note": (f"{total} changes matched; evenly downsampled to {len(rows)}. "
                 "Pass resume_from back as start to walk the skipped detail, "
                 "or narrow start/end for the full-resolution timeline."),
    }
    nxt = _resume_from(rows, timescale_exp)
    if nxt is not None:
        out["resume_from"] = nxt
    return out


def _resume_from(kept: List[Any],
                 timescale_exp: Optional[int] = None) -> Optional[Any]:
    """Where a caller should resume to see the detail this reply skipped.

    Returns the exact time of the second kept row when the timescale is known,
    otherwise its displayed time, or None when it is unavailable. Callers
    pass it back as ``start``.
    """
    if len(kept) < 2 or not isinstance(kept[1], dict):
        return None
    row = kept[1]
    units = row.get("time_units")
    if timescale_exp is not None and isinstance(units, int) and units >= 0:
        # The display time is rounded to four significant digits. A cursor
        # must instead identify the exact tick, or resuming can skip changes.
        return timeutil.format_fst_time_exact(units, timescale_exp)
    return row.get("time")
