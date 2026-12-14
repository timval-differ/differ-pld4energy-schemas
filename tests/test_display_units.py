"""The unit a quantity is shown in is set with NOMAD's `display` annotation."""

from differ_pld4e_schemas.schema_packages.schema_package import m_package


def test_no_quantity_uses_the_deprecated_default_display_unit():
    # The ELN's defaultDisplayUnit is deprecated in NOMAD: `display` replaces it.
    found = []
    for section in m_package.section_definitions:
        for quantity in section.quantities:
            eln = quantity.m_annotations.get('eln')
            if eln and eln.model_dump(exclude_none=True).get('defaultDisplayUnit'):
                found.append(f'{section.name}.{quantity.name}')
    assert not found


def test_display_unit_is_kept():
    from differ_pld4e_schemas.laser import LaserCalibration

    energy = LaserCalibration.m_def.all_quantities['energy_before_chamber']
    assert energy.m_annotations['display'].unit == 'mJ'
