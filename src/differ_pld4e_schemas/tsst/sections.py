"""
The data of a TSST log (`TSSTLog`) and the part of a PLD or SPS logbook that
reads its logs (`TSSTLogs`), cropped to the run. The channels follow the PLD
logs; channels only the SPS logs have (e.g. sputter gun power) are not read yet.
"""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING, Self

import numpy as np
from nomad.datamodel.data import ArchiveSection
from nomad.metainfo import Datetime, Quantity, Reference, Section, SubSection
from nomad.units import ureg

# Sections join the package of their module, shared by the plugin.
from differ_pld4e_schemas import m_package  # noqa: F401
from differ_pld4e_schemas.in_situ.common import (
    ExportedData,
    _file_name,
    block_mean,
    block_size,
    read_raw_files,
)
from differ_pld4e_schemas.in_situ.plotting import AXES, axis_title, line_figure
from differ_pld4e_schemas.references import mainfile_reference
from differ_pld4e_schemas.time_zone import lab_wall_time

from .channels import (
    ChannelGroup,
    GasFlows,
    Heater,
    Laser,
    Manipulator,
    Pressures,
    Pumps,
    Status,
    Valves,
    reducer,
    tsst_unit,
)
from .format import TSST, column_key
from .reader import INSTANT, NotATSSTLog, crop, read_tsst

if TYPE_CHECKING:
    from collections.abc import Callable

    import pandas as pd
    from nomad.datamodel.datamodel import EntryArchive
    from nomad.datamodel.metainfo.plot import PlotlyFigure
    from structlog.stdlib import BoundLogger

CROP_NOTE = (
    'The data read from the logs are cropped to the run: from its start to its '
    'end time, or else to the end of its last step. The files themselves are '
    'kept whole.'
)


class TSSTLog(ExportedData):
    """
    The channels of one TSST log, in SI units. Long logs are averaged over
    blocks of `averaged_samples` samples (states and counters keep the largest
    value of a block), to at most 5000 points.
    """

    m_def = Section(label='TSST log')
    start_time = Quantity(
        type=Datetime,
        description='The time of the first row read; `time` counts from it.',
    )
    heater = SubSection(section_def=Heater)
    pressures = SubSection(section_def=Pressures)
    gas_flows = SubSection(section_def=GasFlows)
    laser = SubSection(section_def=Laser)
    manipulator = SubSection(section_def=Manipulator)
    valves = SubSection(section_def=Valves)
    pumps = SubSection(section_def=Pumps)
    status = SubSection(section_def=Status)

    @classmethod
    def of(cls, path: str, frame: pd.DataFrame, warn=None) -> Self:
        """
        The log of the rows of `frame` (from `reader.read_tsst`). Channels that
        are not known, and values that are missing or not numbers, are left
        out, with a call of `warn`.
        """
        instants = frame[INSTANT]
        seconds = (instants - instants.iloc[0]).dt.total_seconds().to_numpy()
        size = block_size(len(frame))
        log = cls(
            file=path,
            averaged_samples=size,
            start_time=instants.iloc[0].to_pydatetime(),
            time=block_mean(seconds, size),
        )
        unknown = []
        for header in frame.columns.drop(INSTANT):
            if not log._set_channel(header, frame[header].to_numpy(float), size):
                unknown.append(header)
        if warn is not None:
            if unknown:
                warn(f'channels that are not read: {", ".join(unknown)}')
            gaps = frame.columns[frame.isna().any()]
            if len(gaps):
                warn(f'values missing or not numbers in: {", ".join(gaps)}')
        return log

    def _set_channel(self, header: str, values: np.ndarray, size: int) -> bool:
        """Sets the channel of `header`; False if there is none."""
        home = channel_homes().get(column_key(header))
        if home is None:
            return False
        sub_section, quantity = home
        group = getattr(self, sub_section.name)
        if group is None:
            group = sub_section.section_def.section_cls()
            setattr(self, sub_section.name, group)
        values = reducer(quantity)(values, size)
        unit = tsst_unit(quantity)
        group.m_set(quantity, ureg.Quantity(values, unit) if unit else values)
        return True

    def figures(self) -> list[PlotlyFigure]:
        """Temperature, pressure, gas flow and laser over time."""
        time = self.time.to(AXES['time'][1]).magnitude
        name = _file_name(self.file)
        figures = []
        for title, group, axis, layout in FIGURES:
            lines = _lines(self, group, axis, time)
            if lines:
                figures.append(
                    line_figure(
                        f'{TSST} {title}: {name}',
                        lines,
                        axis_title('time'),
                        axis_title(axis),
                        **layout,
                    )
                )
        return figures


# Where the log is in a TSST log entry (`parser.TSSTLogEntry.log`).
WHOLE_LOG_PATH = '/data/log'
# Characters a file name cannot have in a reference to its entry: NOMAD reads
# them as the parts of a URL.
_NOT_IN_REFERENCE = frozenset('#?%')


class CroppedTSSTLog(TSSTLog):
    """The part of a TSST log within the run of a logbook."""

    m_def = Section(label='TSST log within the run')
    whole_log = Quantity(
        type=Reference(TSSTLog.m_def),
        description=(
            'The whole log: the log of the TSST log entry of the same file, '
            'if the file has one.'
        ),
    )


# (title, group, axis, layout): each figure shows the channels of its group
# in the unit of its axis (`figure_channels`). The dashboard plots the same
# (dashboards/common/tsst_chart.py).
FIGURES: tuple[tuple[str, str, str, dict[str, str]], ...] = (
    ('temperature', 'heater', 'temperature', {}),
    ('pressure', 'pressures', 'pressure', {'yaxis_type': 'log'}),
    ('gas flow', 'gas_flows', 'gas_flow', {}),
    ('laser repetition rate', 'laser', 'repetition_rate', {}),
    ('laser pulses', 'laser', 'pulses', {}),
)


def figure_channels(group: str, axis: str) -> list[tuple[str, Quantity]]:
    """(name, quantity) of each channel of the `group` of `TSSTLog` in the unit
    of `axis` (by dimension: e.g. the temperatures of the heater)."""
    unit = ureg(AXES[axis][1]).units
    section = TSSTLog.m_def.all_sub_sections[group].section_def
    return [
        (name, quantity)
        for name, quantity in section.all_quantities.items()
        if (
            ureg(str(quantity.unit)).units if quantity.unit else ureg.dimensionless
        ).dimensionality
        == unit.dimensionality
    ]


def channel_label(name: str) -> str:
    """The name of a channel in a figure, e.g. 'Temp main setpoint'."""
    return name.replace('_', ' ').capitalize()


def _lines(log: TSSTLog, group: str, axis: str, time: np.ndarray) -> list:
    """(name, time, values) of each channel of the `group` of `log` in the unit
    of `axis`."""
    channels: ChannelGroup | None = getattr(log, group)
    if channels is None:
        return []
    unit = AXES[axis][1]
    lines = []
    for name, quantity in figure_channels(group, axis):
        values = channels.m_get(quantity)
        if values is None:
            continue
        if quantity.unit:
            values = values.to(unit).magnitude
        lines.append((channel_label(name), time, values))
    return lines


@cache
def channel_homes() -> dict:
    """Each channel's quantity name -> (sub-section of `TSSTLog`, quantity)."""
    return {
        name: (sub_section, quantity)
        for sub_section in TSSTLog.m_def.all_sub_sections.values()
        for name, quantity in sub_section.section_def.all_quantities.items()
    }


class TSSTLogs(ArchiveSection):
    """
    The part of a PLD or SPS logbook that reads its system logfiles, as TSST
    logs, cropped to the run.
    """

    m_def = Section()
    system_logs = SubSection(
        section_def=CroppedTSSTLog,
        repeats=True,
        description=f'Read-only: read from the system logfiles. {CROP_NOTE}',
    )

    def run_end(self):
        """
        The end of the run: its end time, or else the latest end of its steps
        (the dashboard times the steps, not the run); None if neither is known.
        """
        if self.end_time is not None:
            return self.end_time
        ends = [step.end_time for step in self.steps or [] if step.end_time is not None]
        return max(ends, default=None)

    def read_system_logs(self, archive: EntryArchive, logger: BoundLogger) -> None:
        if archive.m_context is None:
            return
        start, end = self.datetime, self.run_end()
        if self.system_logfiles and end is None:
            logger.warning(
                f'{TSST} logs: the run has no end time and none of its steps has '
                'one, so the logs are read from its start to their end.'
            )
        self.system_logs = read_raw_files(
            archive,
            self.system_logfiles,
            _run_reader(start, end, logger),
            lambda path, error: logger.warning(
                f'{TSST} log: could not read {path}: {error}'
            ),
        )

    def system_log_figures(self) -> list[PlotlyFigure]:
        return [figure for log in self.system_logs or [] for figure in log.figures()]


def _run_reader(start, end, logger: BoundLogger) -> Callable:
    """A reader of the TSST logs of a run from `start` to `end`."""

    def read(path: str, binary) -> CroppedTSSTLog | None:
        def warn(message):
            logger.warning(f'{TSST} log {path}: {message}')

        try:
            frame = read_tsst(binary, warn)
        except NotATSSTLog:
            logger.info(f'{path} is not a {TSST} log: it is kept, not read.')
            return None
        kept = crop(frame, start, end)
        window = f'{_clock(start)} to {_clock(end)}'
        if kept.empty:
            logger.warning(
                f'{TSST} log {path} has no rows within the run ({window}): '
                'nothing is read from it.'
            )
            return None
        logger.info(
            f'{TSST} log {path}: read {_clock(kept[INSTANT].iloc[0])} to '
            f'{_clock(kept[INSTANT].iloc[-1])}, the part within the run ({window}).'
        )
        log = CroppedTSSTLog.of(path, kept, warn)
        if _NOT_IN_REFERENCE.isdisjoint(path):
            log.whole_log = mainfile_reference(path, WHOLE_LOG_PATH)
        else:
            logger.info(
                f'{TSST} log {path}: not linked to the entry of the whole log, as '
                f'its name has one of {" ".join(sorted(_NOT_IN_REFERENCE))}.'
            )
        return log

    return read


def _clock(moment) -> str:
    """`moment` on the lab clock, e.g. '2026-11-03 09:00'; 'open' if None."""
    if moment is None:
        return 'open'
    return lab_wall_time(moment).strftime('%Y-%m-%d %H:%M')
