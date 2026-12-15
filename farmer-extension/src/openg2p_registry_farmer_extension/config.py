from openg2p_registry_core.config import Settings as CoreSettings
from pydantic_settings import SettingsConfigDict

from . import __version__


class Settings(CoreSettings):
    model_config = SettingsConfigDict(
        env_prefix="registry_extensions_", env_file=".env", extra="allow"
    )

    openapi_title: str = "OpenAgriNet Farmer Registry"
    openapi_description: str = "OpenAgriNet Farmer Registry API"
    openapi_version: str = __version__

    # Bulk upload ("Import from file"): what the import template can be saved as,
    # and the largest file accepted (import_file_upload.py).
    import_file_upload_allowed_extensions: str = "xlsx,csv"
    import_file_upload_max_bytes: int = 5 * 1024 * 1024
