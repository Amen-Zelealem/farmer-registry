"""Land sizes and a farmer's land totals are floats: a fixed numeric refused large sizes from earlier systems."""
import re
from pathlib import Path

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
    # the views on land_size are dropped first; land_candidates.sql and reporting_views.sql make them again
    for view in ("fr_rpt_farmer_main_crop", "fr_rpt_farmer", "fr_rpt_land", "oan_land_enrichment_candidates"):
        assert f"public.{view};" in sql, view
