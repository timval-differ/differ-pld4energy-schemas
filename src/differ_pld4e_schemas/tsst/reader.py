"""Reading a TSST log (see `format`) into a table, and cropping it to a run."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import IO

import numpy as np
import pandas as pd

from differ_pld4e_schemas.time_zone import lab_zone

from .format import DATE_COLUMN, EVENT_COLUMN, TIME_COLUMN, TSST, TSST_TIME_FORMAT

# The column of the table that holds the instants of the rows (in UTC).
INSTANT = 'instant'


class NotATSSTLog(ValueError):
    """The file does not start with the header of a TSST log."""


def read_tsst(source: str | IO[bytes], warn=None) -> pd.DataFrame:
    """
    The rows of a TSST log: the instant of each row (`INSTANT`, in UTC) and one
    column of numbers per channel, named as in the header. A log still being
    written may end in a cut-off line: rows whose time cannot be read are left
    out, with a call of `warn`, and values that are not numbers are gaps (NaN).
    """
    try:
        # With `usecols`, rows longer than the header (an event with commas)
        # are cut to its columns instead of refused; `index_col=False` keeps a
        # long first row from being taken for one with an index.
        frame = pd.read_csv(
            source,
            dtype={DATE_COLUMN: str, TIME_COLUMN: str, EVENT_COLUMN: str},
            usecols=lambda _: True,
            index_col=False,
        )
    except (pd.errors.ParserError, UnicodeDecodeError) as error:
        raise ValueError(f'not a readable {TSST} log: {error}') from None
    if list(frame.columns[:2]) != [DATE_COLUMN, TIME_COLUMN]:
        raise NotATSSTLog(
            f'not a {TSST} log: it does not start with "{DATE_COLUMN},{TIME_COLUMN},"'
        )
    if frame.empty:
        raise ValueError(f'the {TSST} log has no rows')
    # Vectorised: the shared `parse_datetime` reads one value at a time, too
    # slow for the ~90 000 rows of a day.
    clock = pd.to_datetime(
        frame.pop(DATE_COLUMN) + ' ' + frame.pop(TIME_COLUMN),
        format=TSST_TIME_FORMAT,
        errors='coerce',
    )
    unreadable = int(clock.isna().sum())
    if unreadable == len(frame):
        raise ValueError(f'no row has a date and time as {TSST} writes them')
    if unreadable and warn is not None:
        warn(f'{unreadable} rows without a readable date and time are left out')
    frame, clock = frame[clock.notna()], clock[clock.notna()]
    # Events are text, not a channel.
    frame = frame.drop(columns=EVENT_COLUMN, errors='ignore')
    # read_csv reads a column of numbers as numbers: only the others have text.
    for name in frame.select_dtypes(exclude='number'):
        frame[name] = pd.to_numeric(frame[name], errors='coerce')
    frame.insert(0, INSTANT, _instants(clock))
    return frame.reset_index(drop=True)


def _instants(clock: pd.Series) -> pd.Series:
    """
    The lab-clock times of a log as instants (UTC). In the hour repeated when
    the clock goes back, the order of the rows tells which one is meant; a log
    with a gap there takes the first one, as `time_zone.lab_instant` does.
    """
    zone = lab_zone()
    try:
        local = clock.dt.tz_localize(
            zone, ambiguous='infer', nonexistent='shift_forward'
        )
    except ValueError:  # an ambiguous time the order of the rows does not settle
        first = np.ones(len(clock), dtype=bool)
        local = clock.dt.tz_localize(zone, ambiguous=first, nonexistent='shift_forward')
    return local.dt.tz_convert(UTC)


def _utc(moment: datetime) -> pd.Timestamp:
    """`moment` as a UTC timestamp; a naive one is taken as UTC, as NOMAD stores it."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return pd.Timestamp(moment).tz_convert(UTC)


def crop(
    frame: pd.DataFrame, start: datetime | None, end: datetime | None
) -> pd.DataFrame:
    """The rows of `frame` from `start` to `end` (either may be None: open)."""
    keep = pd.Series(True, index=frame.index)
    if start is not None:
        keep &= frame[INSTANT] >= _utc(start)
    if end is not None:
        keep &= frame[INSTANT] <= _utc(end)
    return frame[keep]
