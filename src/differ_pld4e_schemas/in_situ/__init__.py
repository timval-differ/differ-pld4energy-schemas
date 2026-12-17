"""
In-situ diagnostics. A measurement is a native NOMAD `Measurement` of one
sample, so NOMAD's search knows the techniques used as methods.

One module per technique (`rheed`, `mic`, `laeds`, `se`), the parts they share
(`common`, `plotting`, `settings`) and the measurement holding them
(`container`). Every name is re-exported here: archives name sections as
'differ_pld4e_schemas.in_situ.<Section>'.
"""

from differ_pld4e_schemas import m_package

from .common import (
    AWAITING_DATA,
    DATA_COMPLETE,
    MAX_POINTS,
    UNREADABLE_DATA,
    ExportedData,
    InSituTechnique,
    block_max,
    block_mean,
    block_size,
    decode_export,
    read_columns,
    read_raw_files,
)
from .container import (
    IN_SITU,
    OES,
    SHG,
    TECHNIQUES,
    InSituTechniques,
    InSituTechniquesEntry,
    MeasuredSample,
    in_situ_figures,
)
from .laeds import LAEDS, LAEDSSpectrum, energy_axis, spectrum_entry_file
from .mic import MIC, MIC_COLUMNS, CurvatureData, MICSettings, split_header, to_unit
from .plotting import SERIES_COLORS, line_figure
from .rheed import (
    RHEED,
    RHEEDCameraSettings,
    RHEEDGunSettings,
    RHEEDVideo,
    ROIIntensity,
    ROIIntensityMap,
)
from .se import SE, SE_METHOD_KEYS, SEData, SESettings, setting_number
from .settings import (
    MIC_DECIMATION_METHODS,
    MIC_DERIVATION_METHODS,
    MIC_FILTER_METHODS,
    MIC_FILTERS,
    MIC_WAFER_MATERIALS,
    OTHER,
    RHEED_COMPRESSIONS,
    RHEED_GUN_LIMITS,
    RHEED_GUN_MAX_FILAMENT_CURRENT_A,
    RHEED_GUN_MAX_VOLTAGE_KV,
    RHEED_IMAGE_MODES,
    RHEED_IMAGE_TYPES,
    RHEED_TRACKING,
)

__all__ = [
    'AWAITING_DATA',
    'block_max',
    'block_mean',
    'block_size',
    'CurvatureData',
    'DATA_COMPLETE',
    'decode_export',
    'energy_axis',
    'ExportedData',
    'IN_SITU',
    'in_situ_figures',
    'InSituTechnique',
    'InSituTechniques',
    'InSituTechniquesEntry',
    'LAEDS',
    'LAEDSSpectrum',
    'line_figure',
    'MAX_POINTS',
    'MeasuredSample',
    'MIC',
    'MIC_COLUMNS',
    'MIC_DECIMATION_METHODS',
    'MIC_DERIVATION_METHODS',
    'MIC_FILTER_METHODS',
    'MIC_FILTERS',
    'MIC_WAFER_MATERIALS',
    'MICSettings',
    'OES',
    'OTHER',
    'read_columns',
    'read_raw_files',
    'RHEED',
    'RHEED_COMPRESSIONS',
    'RHEED_GUN_LIMITS',
    'RHEED_GUN_MAX_FILAMENT_CURRENT_A',
    'RHEED_GUN_MAX_VOLTAGE_KV',
    'RHEED_IMAGE_MODES',
    'RHEED_IMAGE_TYPES',
    'RHEED_TRACKING',
    'RHEEDCameraSettings',
    'RHEEDGunSettings',
    'RHEEDVideo',
    'ROIIntensity',
    'ROIIntensityMap',
    'SE',
    'SE_METHOD_KEYS',
    'SEData',
    'SERIES_COLORS',
    'SESettings',
    'setting_number',
    'SHG',
    'spectrum_entry_file',
    'split_header',
    'TECHNIQUES',
    'to_unit',
    'UNREADABLE_DATA',
    'm_package',
]
