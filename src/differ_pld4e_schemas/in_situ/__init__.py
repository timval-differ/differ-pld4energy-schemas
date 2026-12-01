"""
In-situ diagnostics. A measurement is a native NOMAD `Measurement` of one
sample, so NOMAD's search knows the techniques used as methods.

One module per technique, on what they share (`common`). Entries refer to the
sections as `differ_pld4e_schemas.in_situ.<Section>`, so every name is
available here.
"""

from differ_pld4e_schemas import m_package

# isort: off
# The sections are defined in the order they had when this was one module,
# which imported `sample` first: it is the order of the sections in the schema
# package and in its YAML export.
import differ_pld4e_schemas.sample  # noqa: F401
from differ_pld4e_schemas.in_situ.common import (
    AWAITING_DATA,
    block_mean,
    block_size,
    DATA_COMPLETE,
    decode_export,
    ExportedData,
    InSituTechnique,
    line_figure,
    MAX_POINTS,
    OTHER,
    read_columns,
    SERIES_COLORS,
    UNREADABLE_DATA,
)
from differ_pld4e_schemas.in_situ.rheed import (
    RHEED,
    RHEEDCameraSettings,
    RHEEDGunSettings,
    RHEED_COMPRESSIONS,
    RHEED_GUN_MAX_FILAMENT_CURRENT_A,
    RHEED_GUN_MAX_VOLTAGE_KV,
    RHEED_IMAGE_MODES,
    RHEED_IMAGE_TYPES,
    RHEED_TRACKING,
    ROIIntensity,
    ROIIntensityMap,
)
from differ_pld4e_schemas.in_situ.mic import (
    CurvatureData,
    MIC,
    MICSettings,
    MIC_COLUMNS,
    MIC_DECIMATION_METHODS,
    MIC_DERIVATION_METHODS,
    MIC_FILTERS,
    MIC_FILTER_METHODS,
    MIC_WAFER_MATERIALS,
    split_header,
    to_unit,
)
from differ_pld4e_schemas.in_situ.laeds import (
    energy_axis,
    LAEDS,
    LAEDSSpectrum,
    spectrum_entry_file,
)
from differ_pld4e_schemas.in_situ.se import (
    SE,
    SEData,
    SESettings,
    setting_number,
    SE_METHOD_KEYS,
)
from differ_pld4e_schemas.in_situ.measurements import (
    InSituTechniques,
    InSituTechniquesEntry,
    IN_SITU,
    MeasuredSample,
    OES,
    SHG,
    TECHNIQUES,
)
# isort: on

__all__ = [
    'AWAITING_DATA',
    'block_mean',
    'block_size',
    'CurvatureData',
    'DATA_COMPLETE',
    'decode_export',
    'energy_axis',
    'ExportedData',
    'InSituTechnique',
    'InSituTechniques',
    'InSituTechniquesEntry',
    'IN_SITU',
    'LAEDS',
    'LAEDSSpectrum',
    'line_figure',
    'MAX_POINTS',
    'MeasuredSample',
    'MIC',
    'MICSettings',
    'MIC_COLUMNS',
    'MIC_DECIMATION_METHODS',
    'MIC_DERIVATION_METHODS',
    'MIC_FILTERS',
    'MIC_FILTER_METHODS',
    'MIC_WAFER_MATERIALS',
    'm_package',
    'OES',
    'OTHER',
    'read_columns',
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
    'SE',
    'SEData',
    'SERIES_COLORS',
    'SESettings',
    'setting_number',
    'SE_METHOD_KEYS',
    'SHG',
    'spectrum_entry_file',
    'split_header',
    'TECHNIQUES',
    'to_unit',
    'UNREADABLE_DATA',
]
