"""The Farmer registration (data migration) form asks every Yes/No question as an optional dropdown.

Both Farmer forms show the same sections (register-metadata/g2p_register_sections.sql), where the radios and the
required Yes/No questions are set for Farmer registration. A record from an earlier system may hold none of these
answers, so on the data migration form, as served and as checked on save and submit: a radio is a dropdown, and no
Yes/No question is required ("Select" leaves it empty: null). The farmer's data consent is the exception: a required
radio on both forms. Farmer registration is served and checked unchanged.
"""
import copy

MIGRATION_FORM_ID = "2435238a-43be-4547-87a1-711206444afd"
# Asked as on Farmer registration: required on both forms.
UNCHANGED = frozenset({"consent_form"})


def _yes_no(widget: dict) -> bool:
    values = [o.get("value") for o in (widget.get("widget-data-source") or {}).get("options") or [] if isinstance(o, dict)]
    return bool(values) and all(isinstance(v, bool) for v in values)


def _relax(node):
    if isinstance(node, list):
        for item in node:
            _relax(item)
    elif isinstance(node, dict):
        if node.get("widget-id") in UNCHANGED:
            return
        if node.get("widget") == "radio":
            node["widget"] = "select"
            fmt = {k: v for k, v in (node.get("widget-data-format") or {}).items() if k != "layout"}
            node.pop("widget-data-format", None)
            if fmt:
                node["widget-data-format"] = fmt
        if node.get("widget") == "select" and _yes_no(node):
            node["widget-required"] = False
            options = node.get("widget-data-options")
            if isinstance(options, dict) and isinstance(options.get("actions"), list):
                options["actions"] = [a for a in options["actions"] if not (isinstance(a, dict) and a.get("action") == "require")]
        for value in node.values():
            _relax(value)


def for_form(form_id, schema):
    """The section schema as the form shows and checks it."""
    if str(form_id) != MIGRATION_FORM_ID or not schema:
        return schema
    schema = copy.deepcopy(schema)
    _relax(schema)
    return schema


def install():
    """Serve the data migration form's sections relaxed; get_component() returns the first registered instance."""
    from openg2p_fastapi_common.context import component_registry
    from openg2p_registry_core.services.g2p_intake_form_metadata_service import G2PIntakeFormMetadataService

    class MigrationFormMetadataService(G2PIntakeFormMetadataService):
        async def render_intake_form(self, form_id: str):
            rendered = await super().render_intake_form(form_id)
            for tab in rendered.tabs:
                for section in tab.sections:
                    section.section_ui_schema = for_form(form_id, section.section_ui_schema)
            return rendered

    current = G2PIntakeFormMetadataService.get_component()
    if type(current).__name__ == "MigrationFormMetadataService":
        return current
    service = MigrationFormMetadataService()
    component_registry.remove(service)
    first = next((i for i, c in enumerate(component_registry) if isinstance(c, G2PIntakeFormMetadataService)),
                 len(component_registry))
    component_registry.insert(first, service)
    return service
