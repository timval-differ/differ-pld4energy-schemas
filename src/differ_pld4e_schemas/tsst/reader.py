"""Reading a TSST log (see `format`) into a table, and cropping it to a run."""

from __future__ import annotations

import csv
import io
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
    The rows of a TSST log: the instant of each row (`INSTANT`, in UTC), one
    column of numbers per channel, named as in the header, and for a log with
    events their text (`EVENT_COLUMN`, NaN in a row without one). A log still
    being written may end in a cut-off line: rows whose time cannot be read are
    left out, with a call of `warn`, and values that are not numbers are gaps
    (NaN).
    """
    if isinstance(source, str):
        with open(source, 'rb') as binary:
            return read_tsst(binary, warn)
    source = _rewindable(source)
    start = source.tell() if source.seekable() else 0
    try:
        # With `usecols`, rows longer than the header (an event with commas)
        # are cut to its columns instead of refused; `index_col=False` keeps a
        # long first row from being taken for one with an index. TSST writes
        # no quotes: a quote in an event is text.
        frame = pd.read_csv(
            source,
            dtype={DATE_COLUMN: str, TIME_COLUMN: str, EVENT_COLUMN: str},
            usecols=lambda _: True,
            index_col=False,
            quoting=csv.QUOTE_NONE,
        )
    except (pd.errors.ParserError, UnicodeDecodeError) as error:
        raise ValueError(f'not a readable {TSST} log: {error}') from None
    if list(frame.columns[:2]) != [DATE_COLUMN, TIME_COLUMN]:
        raise NotATSSTLog(
            f'not a {TSST} log: it does not start with "{DATE_COLUMN},{TIME_COLUMN},"'
        )
    if frame.empty:
        raise ValueError(f'the {TSST} log has no rows')
    if EVENT_COLUMN in frame.columns:
        source.seek(start)
        frame[EVENT_COLUMN] = _whole_events(source, frame, warn)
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
    # read_csv reads a column of numbers as numbers: only the others have text.
    for name in frame.select_dtypes(exclude='number').columns.drop(
        EVENT_COLUMN, errors='ignore'
    ):
        frame[name] = pd.to_numeric(frame[name], errors='coerce')
    frame.insert(0, INSTANT, _instants(clock))
    return frame.reset_index(drop=True)


# A character no line of a log has: read with it as the separator, each line
# is one field.
_WHOLE_LINE = '\x01'


def _whole_events(source: IO[bytes], frame: pd.DataFrame, warn) -> pd.Series:
    """
    The events of the rows of `frame` with their commas: read_csv cut them at
    the first. Each row with an event is read again as a whole line (`source`
    at the start of the log), from the column of the events on; a row without
    one is NaN.
    """
    events = frame[EVENT_COLUMN].str.strip()
    events = events.where(events != '')
    if events.isna().all():
        return events
    lines = pd.read_csv(
        source,
        sep=_WHOLE_LINE,
        header=0,
        names=['line'],
        usecols=[0],
        dtype=str,
        index_col=False,
        quoting=csv.QUOTE_NONE,
    )['line']
    if len(lines) != len(frame):
        if warn is not None:
            warn('events with commas are kept up to their first comma')
        return events
    column = frame.columns.get_loc(EVENT_COLUMN)
    found = events.notna()
    events.loc[found] = lines[found].str.split(',', n=column).str[column].str.strip()
    return events


def _rewindable(source: IO[bytes]) -> IO[bytes]:
    """
    `source`, readable a second time if the events of its log have to be read
    again (`_whole_events`): a stream that cannot seek is read into memory
    then, but only for a log with events (a PLD log can be hundreds of MB).
    """
    if source.seekable():
        return source
    header = source.readline()
    names = header.decode('utf-8', errors='replace').rstrip('\r\n').split(',')
    if EVENT_COLUMN in names:
        return io.BytesIO(header + source.read())
    return io.BufferedReader(_Prepended(header, source))


class _Prepended(io.RawIOBase):
    """The bytes `head`, then the rest of the stream `rest`."""

    def __init__(self, head: bytes, rest: IO[bytes]):
        self._head = head
        self._rest = rest

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        data = self._head[: len(buffer)] or self._rest.read(len(buffer))
        self._head = self._head[len(data) :] if self._head else b''
        buffer[: len(data)] = data
        return len(data)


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
