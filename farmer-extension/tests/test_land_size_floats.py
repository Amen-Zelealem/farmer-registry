"""Land sizes and a farmer's land totals are floats: a fixed numeric refused large sizes from earlier systems.
They keep 6 decimals, saved and shown: a parcel of 0.899767 ha is not 0.90."""
import importlib
import re
import sys
import types
from pathlib import Path

# derived.py has no framework imports: loaded as test_derived.py loads it, without the registry installed
_package = types.ModuleType("oan_register_domain")
_package.__path__ = [str(Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension/register_domain")]
sys.modules.setdefault("oan_register_domain", _package)
derived = importlib.import_module("oan_register_domain.derived")

SRC = Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension"
TOTALS = ("total_land_area", "total_land_owned_area", "total_land_rent_area", "total_land_crop_sharing_area")


def test_the_columns_are_floats():
    fields = (SRC / "register_domain/fields.py").read_text()
    for column in (*TOTALS, "area_in_hectare"):
        assert re.search(rf'"{column}": \(Float, float\)', fields), column
    land = (SRC / "register_domain/models/land.py").read_text()
    assert "land_size: Mapped[float] = mapped_column(Float, nullable=True)" in land


def test_an_existing_database_is_changed_once():
    sql = (SRC / "native_schema_compat.sql").read_text()
    assert "TYPE numeric(16,2)" not in sql  # nothing turns the totals back into a fixed numeric
    for column in (*TOTALS, "land_size", "area_in_hectare"):
        assert f"'{column}'" in sql, column
    # only a numeric column is changed: every boot after the first changes nothing
    assert sql.count("AND data_type = 'numeric') THEN") == 2
    assert sql.count("TYPE double precision USING %I::double precision") == 2
    # the views on land_size are dropped first; nrlais/candidates.sql and reporting_views.sql make them again
    for view in ("fr_rpt_farmer_main_crop", "fr_rpt_farmer", "fr_rpt_land", "oan_land_enrichment_candidates"):
        assert f"public.{view};" in sql, view


def test_the_totals_keep_six_decimals():
    assert derived.land_rollup([("owner", 0.899767)])["total_land_area"] == 0.899767
    rollup = derived.land_rollup([("owner", 0.899767), ("tenant", 0.100001)])
    assert (rollup["total_land_area"], rollup["total_land_owned_area"], rollup["total_land_rent_area"]) == (
        0.999768, 0.899767, 0.100001)
    assert derived.hectares(0.899767, "HECTARE") == 0.899767


def test_the_forms_show_six_decimals():
    sections = (SRC / "meta_data/register-metadata/g2p_register_sections.sql").read_text()
    places = {}
    for m in re.finditer(r'"decimalPlaces": (\d+)', sections):
        head = sections[sections.rfind('"widget": ', 0, m.start()):m.start()]
        key = re.search(r'"(?:column-key|widget-id)": "([^"]+)"', head)
        if key:
            places.setdefault(key.group(1), set()).add(int(m.group(1)))
    for column in (*TOTALS, "land_size", "area_in_hectare"):
        assert places.get(column) == {6}, (column, places.get(column))
