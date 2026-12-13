"""Register OAN services using native CELERY_IMPORTS in worker and beat.

Native processes keep their own database engine, tasks and schedules. In
particular beat's synchronous engine must not enter an API async initializer.
OAN's tasks, the functional-id re-publish (fr_id_republish.py) and the Fayda recheck of a
changed ID (fayda_recheck.py), are added beside them: registered in the worker, scheduled by beat.
"""
from .fayda_recheck import install as install_fayda_recheck
from .fr_id_republish import install as install_fr_id_republish
from .runtime import install

install()
install_fr_id_republish()
install_fayda_recheck()
