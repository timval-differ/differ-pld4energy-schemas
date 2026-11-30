"""
RHEED: the intensity of regions of interest over time, exported by the KSA 400
software, and the settings of its camera and gun.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nomad.datamodel.data import ArchiveSection
from nomad.datamodel.metainfo.plot import PlotlyFigure, PlotSection
from nomad.metainfo import Datetime, MEnum, Quantity, Section, SubSection

from differ_pld4e_schemas import m_package
from differ_pld4e_schemas.in_situ.common import (
    OTHER,
    ExportedData,
    InSituTechnique,
    _file_name,
    _files,
    _setting,
    _technique_exports,
    block_mean,
    block_size,
    decode_export,
    line_figure,
    read_columns,
)

if TYPE_CHECKING:
    from nomad.datamodel.datamodel import EntryArchive
    from structlog.stdlib import BoundLogger

__all__ = [
    'm_package',
    'RHEED',
    'RHEEDCameraSettings',
    'RHEEDGunSettings',
    'RHEED_COMPRESSIONS',
    'RHEED_GUN_MAX_FILAMENT_CURRENT_A',
    'RHEED_GUN_MAX_VOLTAGE_KV',
    'RHEED_IMAGE_MODES',
    'RHEED_IMAGE_TYPES',
    'RHEED_TRACKING',
    'ROIIntensity',
    'ROIIntensityMap',
]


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
        series = [(f'ROI {roi.roi}', roi.intensity) for roi in self.rois or []]
        return [
            line_figure(
                f'RHEED ROI intensity: {_file_name(self.file)}',
                self.time.to('s').magnitude,
                series,
                'Intensity (a.u.)',
            )
        ]


RHEED_IMAGE_TYPES = ('Single image', OTHER)
RHEED_TRACKING = ('On', 'Off', OTHER)
RHEED_IMAGE_MODES = ('Grayscale', OTHER)
RHEED_COMPRESSIONS = ('None', OTHER)
# The limits of the RHEED gun's supply.
RHEED_GUN_MAX_VOLTAGE_KV = 30
RHEED_GUN_MAX_FILAMENT_CURRENT_A = 1.7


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


class RHEEDGunSettings(ArchiveSection):
    """The settings of the RHEED electron gun."""

    m_def = Section(label='RHEED gun settings')
    voltage = _setting(
        float,
        f'Acceleration voltage, 0-{RHEED_GUN_MAX_VOLTAGE_KV} kV.',
        unit='V',
        display_unit='kV',
    )
    filament_current = _setting(
        float, f'0-{RHEED_GUN_MAX_FILAMENT_CURRENT_A} A.', unit='A'
    )

    def normalize(self, archive: EntryArchive, logger: BoundLogger) -> None:
        super().normalize(archive, logger)
        # The dashboard refuses these; a value typed in NOMAD's editor is kept,
        # with a warning, as the entry cannot be refused there.
        limits = (
            ('voltage', 'voltage', RHEED_GUN_MAX_VOLTAGE_KV, 'kV'),
            (
                'filament_current',
                'filament current',
                RHEED_GUN_MAX_FILAMENT_CURRENT_A,
                'A',
            ),
        )
        for name, label, maximum, unit in limits:
            value = self.m_get(name)
            if value is None:
                continue
            magnitude = value.to(unit).magnitude
            if not 0 <= magnitude <= maximum:
                logger.warning(
                    f'RHEED gun {label} {magnitude:g} {unit} is outside the '
                    f'range of the gun, 0-{maximum} {unit}.'
                )


class RHEED(InSituTechnique, PlotSection):
    """
    RHEED captures from the KSA 400 software. The exported ROI intensity maps
    (.txt) are read into `roi_intensities` and plotted.
    """

    m_def = Section(label='RHEED')
    camera_settings = SubSection(section_def=RHEEDCameraSettings)
    gun_settings = SubSection(section_def=RHEEDGunSettings)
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
