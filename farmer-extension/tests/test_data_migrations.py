"""The staff API runs data_migrations/ itself, so what a file reports has to reach the application log."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

pytest.importorskip("openg2p_registry_core")


class Driver:
    def add_log_listener(self, listener):
        self.listener = listener

    async def execute(self, sql):
        self.listener(self, SimpleNamespace(severity="NOTICE", message="reported by the file"))


class Connection:
    @asynccontextmanager
    async def begin(self):
        yield

    async def execute(self, statement):
        pass

    async def get_raw_connection(self):
        return SimpleNamespace(driver_connection=Driver())

    async def invalidate(self):
        pass


class Engine:
    @asynccontextmanager
    async def connect(self):
        yield Connection()


def test_database_notices_are_logged_with_the_file_name(monkeypatch):
    from openg2p_registry_farmer_extension import app

    logged = []
    monkeypatch.setattr(app, "dbengine", SimpleNamespace(get=lambda: Engine()))
    monkeypatch.setattr(app._logger, "warning", lambda text, *args: logged.append(text % args))
    asyncio.run(app.run_data_migrations())

    assert "27_compact_ids.sql: NOTICE: reported by the file" in logged
