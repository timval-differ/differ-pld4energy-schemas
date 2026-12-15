"""
A TSST log uploaded on its own: NOMAD's parser makes it an entry of its own,
with the whole log (a logbook keeps only the part within its run).
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from nomad.datamodel.data import EntryData
from nomad.datamodel.metainfo.plot import PlotSection
from nomad.metainfo import Section, SubSection
from nomad.parsing import MatchingParser

# Sections join the package of their module, shared by the plugin.
from differ_pld4e_schemas import m_package  # noqa: F401

from .format import TSST
from .reader import read_tsst
from .sections import TSSTLog

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger


class TSSTLogEntry(PlotSection, EntryData):
    """A whole TSST log, read from the file of this entry."""

    m_def = Section(label='TSST log')
    log = SubSection(section_def=TSSTLog, description='Read-only: read from the file.')

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        self.figures = self.log.figures() if self.log is not None else []


class TSSTParser(MatchingParser):
    """Reads a TSST log into a `TSSTLogEntry`."""

    def parse(
        self,
        mainfile: str,
        archive: EntryArchive,
        logger: BoundLogger,
        child_archives=None,
    ) -> None:
        path = archive.metadata.mainfile if archive.metadata else None
        path = path or os.path.basename(mainfile)

        def warn(message):
            logger.warning(f'{TSST} log: {message}')

        with open(mainfile, 'rb') as binary:
            frame = read_tsst(binary, warn)
        archive.data = TSSTLogEntry(log=TSSTLog.of(path, frame, warn))
