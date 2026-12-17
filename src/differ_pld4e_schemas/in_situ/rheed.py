"""RHEED: ROI intensities from kSA 400 exports, and its settings."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nomad.datamodel.data import ArchiveSection
from nomad.datamodel.metainfo.plot import PlotlyFigure, PlotSection
from nomad.metainfo import Datetime, MEnum, Quantity, Section, SubSection

# Sections join the package of their module, shared by the plugin.
from differ_pld4e_schemas import m_package  # noqa: F401

from .common import (
    ExportedData,
    InSituTechnique,
    _file_name,
    _files,
    _technique_exports,
    block_mean,
    block_size,
    decode_export,
    read_columns,
)
from .plotting import AXES, axis_title, line_figure
from .settings import (
    RHEED_COMPRESSIONS,
    RHEED_GUN_LIMITS,
    RHEED_IMAGE_MODES,
    RHEED_IMAGE_TYPES,
    RHEED_TRACKING,
    _setting,
)

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger


class ROIIntensity(ArchiveSection):
    """The intensity in one region of interest (ROI) over time."""

    m_def = Section(label='ROI intensity')
    roi = Quantity(
        type=int, description='Number of the ROI, in the order of the export.'
    )
    intensity = Quantity(
        type=float,
        shape=['*'],
        description='Intensity in the ROI as exported by KSA 400 (arbitrary units).',
    )


class ROIIntensityMap(ExportedData):
    """
    The ROI intensities of one exported file of KSA 400 (.txt): columns
    separated by white space, the time in s and then one column per ROI.
    """

    m_def = Section(label='ROI intensity map')
    rois = SubSection(section_def=ROIIntensity, repeats=True)

    @classmethod
    def read(cls, path: str, lines) -> ROIIntensityMap:
        _, columns = read_columns(lines)
        size = block_size(columns.shape[1])
        columns = block_mean(columns, size)
        return cls(
            file=path,
            averaged_samples=size,
            time=columns[0],
            rois=[
                ROIIntensity(roi=number, intensity=intensity)
                for number, intensity in enumerate(columns[1:], 1)
            ],
        )

    def figures(self) -> list[PlotlyFigure]:
        time = self.time.to(AXES['time'][1]).magnitude
        lines = [(f'ROI {roi.roi}', time, roi.intensity) for roi in self.rois or []]
        return [
            line_figure(
                f'RHEED ROI intensity: {_file_name(self.file)}',
                lines,
                axis_title('time'),
                axis_title('roi_intensity'),
            )
        ]


class RHEEDCameraSettings(ArchiveSection):
    """The settings of the RHEED camera, as shown in the KSA 400 software."""

    m_def = Section(label='RHEED camera settings')
    image_type = _setting(MEnum(*RHEED_IMAGE_TYPES))
    exposure_time = _setting(float, unit='s', display_unit='ms')
    frames_averaged = _setting(int, 'Number of frames averaged ("Average").')
    background_subtraction = _setting(float)
    tracking = _setting(MEnum(*RHEED_TRACKING))
    delay = _setting(float, unit='s')
    width = _setting(int, 'Image width in pixels.')
    height = _setting(int, 'Image height in pixels.')
    mode = _setting(MEnum(*RHEED_IMAGE_MODES))
    bit_depth = _setting(int)
    compression = _setting(MEnum(*RHEED_COMPRESSIONS))
    data_recorded = _setting(
        Datetime, 'When the data was recorded ("Data recorded" in KSA 400).'
    )
    elapsed_time = _setting(float, unit='s')


class RHEEDVideo(ArchiveSection):
    """
    A video recorded with KSA 400 (.avi or .imm). The video itself is not
    uploaded, as it often takes several GB: its metadata is kept, and where it
    is stored, if anywhere.
    """

    m_def = Section(label='RHEED video')
    file_name = _setting(str, 'Name of the video file, e.g. growth.avi.')
    location = _setting(
        str,
        'Where the video is kept outside NOMAD, if anywhere: a path on the lab '
        'storage or a link (URL).',
    )
    file_size = _setting(
        float, 'Size of the video file.', unit='byte', display_unit='GB'
    )
    frame_rate = _setting(float, 'Frames per second.', unit='Hz')
    duration = _setting(float, 'Length of the video.', unit='s')


def _gun_range(name: str) -> str:
    """The range of a gun setting, e.g. '0-30 kV'."""
    maximum, unit = RHEED_GUN_LIMITS[name]
    return f'0-{maximum} {unit}'


class RHEEDGunSettings(ArchiveSection):
    """The settings of the RHEED electron gun."""

    m_def = Section(label='RHEED gun settings')
    voltage = _setting(
        float,
        f'Acceleration voltage, {_gun_range("voltage")}.',
        unit='V',
        display_unit='kV',
    )
    filament_current = _setting(float, f'{_gun_range("filament_current")}.', unit='A')

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        # The dashboard refuses these; a value typed in NOMAD's editor is kept,
        # with a warning, as the entry cannot be refused there.
        for name, (maximum, unit) in RHEED_GUN_LIMITS.items():
            label = name.replace('_', ' ')
            value = self.m_get(name)
            if value is None:
                continue
            magnitude = value.to(unit).magnitude
            if not 0 <= magnitude <= maximum:
                logger.warning(
                    f'RHEED gun {label} {magnitude:g} {unit} is outside the '
                    f'range of the gun, {_gun_range(name)}.'
                )


class RHEED(InSituTechnique, PlotSection):
    """
    RHEED captures from the KSA 400 software. The exported ROI intensity maps
    (.txt) are read into `roi_intensities` and plotted. A video is described in
    `video`, not uploaded.
    """

    m_def = Section(label='RHEED')
    camera_settings = SubSection(section_def=RHEEDCameraSettings)
    gun_settings = SubSection(section_def=RHEEDGunSettings)
    video = SubSection(section_def=RHEEDVideo)
    pattern_native_files = _files('Pattern captures, native KSA 400 format (.img).')
    pattern_export_files = _files('Pattern captures, exported images (.png).')
    roi_intensity_native_files = _files(
        'ROI intensity maps, native KSA 400 format (.kdt).'
    )
    roi_intensity_export_files = _files('ROI intensity maps, exported (.txt).')
    roi_intensities = SubSection(
        section_def=ROIIntensityMap,
        repeats=True,
        description='Read-only: read from the exported ROI intensity maps.',
    )

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        if archive.m_context is None:
            # Without the upload's files, keep what was read before.
            return
        self.roi_intensities = _technique_exports(
            self,
            archive,
            logger,
            self.roi_intensity_export_files,
            lambda path, data: ROIIntensityMap.read(path, decode_export(data)),
        )
        self.figures = [f for m in self.roi_intensities for f in m.figures()]
