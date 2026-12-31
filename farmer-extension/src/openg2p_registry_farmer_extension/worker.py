"""Register OAN services using native CELERY_IMPORTS in worker and beat.

Native processes keep their own database engine, tasks and schedules. In
particular beat's synchronous engine must not enter an API async initializer.
OAN's tasks, the functional-id re-publish (fr_id_republish.py), the Fayda check of a changed or
unchecked ID (nidp/recheck.py) and the NRLAIS lookup of every land on a form with a Land ID
and no NRLAIS answer (nrlais/recheck.py), are added beside them: registered in the worker, scheduled by beat.
"""
from .external_integrations.nidp.recheck import install as install_fayda_recheck
from .farmer_notice_publish import install as install_farmer_notice_publisher
from .fr_id_republish import install as install_fr_id_republish
from .external_integrations.nrlais.recheck import install as install_land_recheck
from .runtime import install

install()
install_farmer_notice_publisher()
install_fr_id_republish()
install_fayda_recheck()
install_land_recheck()
