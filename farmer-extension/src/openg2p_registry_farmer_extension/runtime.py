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
    from .odk import install as install_odk
    from .nrlais import install as install_nrlais
    from .household_roster_head import install as install_household_roster_head

    install_registrant_auth_compat()
    install_farmer_household_check()
    install_attribute_messages()
    install_outgest_json()
    install_odk()
    # After ODK's: NRLAIS's ingest wraps it (nrlais/ingest.py).
    install_nrlais()
    install_dci_photo()
    # The worker builds and recounts households from the ingestion pipeline (ODK, Pula);
    # without this the head is counted twice there, as app.py already prevents in the API.
    install_household_roster_head()
    install_record_image_url_resolution()
