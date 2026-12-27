"""The farmer list's filters and result columns (register-metadata/g2p_register_schemas.sql),
read from the seed itself, so they run without the registry installed.

Core's FilterBuilder accepts at most 10 filter fields, its filter types are
fixed, and a filter on a column the Farmer model does not map is dropped."""

import sys
import re
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import definitions  # noqa: E402

SRC = Path(__file__).parents[1] / "src/openg2p_registry_farmer_extension"
FARMER = "a1a4d25a-1cd4-4356-abac-985a0b3c6bcd"
FIELDS = (SRC / "register_domain/fields.py").read_text(encoding="utf-8")
CORE_FILTER_TYPES = {"dropdown", "text", "date_range", "number_range", "boolean"}
# Columns of the upstream farmer table and core's register mixin used here.
UPSTREAM_COLUMNS = {"first_name", "last_name", "gender", "birth_date", "registration_date", "record_status"}


def _filter_schema():
    return definitions.register(FARMER, "g2p_register_schemas")["filter_schema"]


def _oan_farmer_field(name):
    return re.search(rf'^\s+"{name}": \(', FIELDS, re.MULTILINE) is not None


def test_the_farmer_list_filters():
    schema = _filter_schema()
    assert [f["field_name"] for f in sorted(schema, key=lambda f: f["order"])] == [
        "first_name", "last_name", "gender", "birth_date", "region_name", "zone_name", "woreda_name",
        "kebele_name", "registration_date", "record_status"]
    assert len(schema) <= 10
    by_name = {f["field_name"]: f for f in schema}
    assert by_name["record_status"]["display_label"] == "Status"
    assert by_name["registration_date"]["filter_type"] == "date_range"
    assert "between" in by_name["registration_date"]["allowed_operators"]
    for level in ("region", "zone", "woreda", "kebele"):
        assert by_name[f"{level}_name"]["display_label"] == level.title()
        assert by_name[f"{level}_name"]["filter_type"] == "text"


def test_every_filter_is_a_core_type_on_a_mapped_column():
    for field in _filter_schema():
        assert field["filter_type"] in CORE_FILTER_TYPES, field
        assert 1 <= len(field["allowed_operators"]) and field["display_label"].strip()
        assert "_" not in field["display_label"], field
        name = field["field_name"]
        assert name in UPSTREAM_COLUMNS or _oan_farmer_field(name), name


def _result_schema():
    return definitions.register(FARMER, "g2p_register_schemas")["search_result_schema"]


def _domain_json_translations():
    path = Path(__file__).resolve().parents[2] / "translation/domain.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_list_shows_land_plots_and_mobile_number_first():
    # The staff portal's card and list views show the first six result columns.
    schema = sorted(_result_schema(), key=lambda f: f["order"])
    assert [f["field_name"] for f in schema[:6]] == [
        "functional_record_id", "first_name", "last_name", "primary_phone_number", "total_land_area", "total_plots"]
    labels = {f["field_name"]: f["display_label"] for f in schema}
    assert labels["total_land_area"] == "Total land (hectares)"
    assert labels["total_plots"] == "Total plots"
    assert labels["primary_phone_number"] == "Mobile number"
    assert labels["last_name"] == "Grandfather's name"
    assert _oan_farmer_field("total_plots") and _oan_farmer_field("primary_phone_number")


def test_the_list_api_still_returns_every_column():
    names = [f["field_name"] for f in _result_schema()]
    assert len(names) == len(set(names)) == 16
    assert {"middle_name", "gender", "birth_date", "region_name", "zone_name", "woreda_name", "kebele_name",
            "marital_status", "education_level", "record_status"} <= set(names)
    assert sorted(f["order"] for f in _result_schema()) == list(range(1, 17))


def test_record_status_is_a_later_mapped_column_and_labeled_status():
    schema = sorted(_result_schema(), key=lambda field: field["order"])
    by_name = {field["field_name"]: field for field in schema}
    assert by_name["record_status"]["display_label"] == "Status"
    assert by_name["record_status"]["order"] == 16
    assert "record_status" in UPSTREAM_COLUMNS or _oan_farmer_field("record_status")
    assert "record_status" in [field["field_name"] for field in schema[6:]]
    assert definitions.translations()["record_status"] == by_name["record_status"]["display_label"]
    assert _domain_json_translations()["record_status"] == by_name["record_status"]["display_label"]


def test_registration_date_is_filled_at_migration_from_the_first_approval():
    app = (SRC / "app.py").read_text(encoding="utf-8")
    fill = app[app.index("LIST_SUMMARY_BACKFILL = ("):app.index("async def fill_list_summary")]
    statement = fill[fill.index("SET registration_date"):]
    assert "min(h.approved_at)" in statement and "g2p_register_history_farmers" in statement
    assert "f.last_approved_at, f.created_at" in statement
    assert "WHERE f.registration_date IS NULL" in statement


def test_the_derived_list_columns_have_a_header_and_are_floats():
    # The list's header is the translation of the field name (upstream register
    # page: t.has(key) ? t(key) : key), not display_label; without a key the
    # officer sees "primary_phone_number". The land total is shown as stored.
    translations = definitions.translations()
    for name in ("primary_phone_number", "total_land_area", "total_plots"):
        assert translations[name] and "_" not in translations[name], name
    assert re.search(r'"total_land_area": \(Float,', FIELDS)


def test_the_last_name_header_matches_its_display_label():
    # The list header is t("last_name"), so it must say what display_label says.
    labels = {f["field_name"]: f["display_label"] for f in _result_schema()}
    assert definitions.translations()["last_name"] == labels["last_name"]
