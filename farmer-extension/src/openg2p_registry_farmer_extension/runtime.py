"""Register OAN components after each native process initializes its services.

Worker and beat retain their native engines and configuration. Registration has
no API initializer, migration, task replacement or scheduler side effects.
"""


def install():
    from .register_domain.services import (
        install_farmer_household_check,
        install_registrant_auth_compat,
    )
    from .register_domain.services.attribute_messages import install_attribute_messages
    from .register_domain.services.outgest_json import install_outgest_json
    from .register_domain.services.dci_photo import install_dci_photo
    from .register_domain.services.g2p_intake_form_data_service import (
        install_record_image_url_resolution,
    )
    from .ingestion_pipeline import install as install_partner_ingest
    from .external_integrations.nrlais.ingest import install as install_nrlais
    from .external_integrations.nidp.ingest import install as install_nidp
    from .external_integrations.pula.ingest import install as install_pula_form_updates
    from .household_roster_head import install as install_household_roster_head
    from .awe_change_source import install as install_awe_change_source
    from .import_file_upload import install as install_import_file_upload

    install_registrant_auth_compat()
    install_farmer_household_check()
    install_attribute_messages()
    install_outgest_json()
    install_partner_ingest()
    install_nrlais()
    install_nidp()  # after NRLAIS: it takes the NRLAIS service's place
    install_pula_form_updates()  # after NIDP: it takes the NIDP service's place
    install_dci_photo()
    install_household_roster_head()
    install_import_file_upload()
    install_record_image_url_resolution()
    install_awe_change_source()
