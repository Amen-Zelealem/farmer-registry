#!/usr/bin/env python3
"""Settle the active outgoing WebSub topics after a fresh install, in the EXISTING staff API pod.

A fresh install empties the Farmer database but not the shared WebSub hub, which keeps the
topics it was given before. The outgestion worker registers every PENDING topic at the hub; the
hub answers a topic it already knows with "Topic has already registered with the Hub" (hub.mode
denied, HTTP 200), so the row ends FAILED and the partner API refuses the callers of that topic.

For each active topic that is not PROCESSED this asks the hub to register it, as the worker does.
A topic the hub accepts, or already has, is PROCESSED. Anything else (hub unreachable, any other
denial) fails the step. A worker retry still in flight can overwrite a row after this has set it,
so it repeats until two checks in a row find nothing to settle. Inactive topics (the consent
topic) are left alone. It runs in the staff API pod, whose database and hub settings it reads
from the environment; nothing is printed that is secret.
"""

import asyncio
import os
import sys
from urllib.parse import parse_qs

PROCESSED = "PROCESSED"
ALREADY = "already registered"
ROUNDS = 20
PAUSE = 15


def hub_accepts(status_code, body):
    """True when the hub registered the topic or says it already has it; else the refusal."""
    fields = parse_qs(body or "", keep_blank_values=True)
    reason = fields.get("hub.reason", [""])[0]
    if status_code >= 400:
        raise RuntimeError(f"hub answered HTTP {status_code}")
    if fields.get("hub.mode", [""])[0] == "denied":
        if ALREADY in reason.lower():
            return True
        raise RuntimeError(f"hub denied the registration: {reason}")
    return True


async def settle(connection, register, pause=PAUSE, rounds=ROUNDS):
    """Return 0 when two checks in a row find every active topic PROCESSED, else 1."""
    quiet = 0
    for _ in range(rounds):
        rows = await connection.fetch(
            'SELECT topic_id, websub_topic FROM outgoing_topics'
            ' WHERE is_active AND websub_register_status IS DISTINCT FROM $1 ORDER BY topic_id',
            PROCESSED,
        )
        if not rows:
            quiet += 1
            if quiet == 2:
                return 0
        else:
            quiet = 0
            for row in rows:
                await register(row["websub_topic"])
                await connection.execute(
                    'UPDATE outgoing_topics SET websub_register_status = $1,'
                    ' websub_register_datetime = now(), websub_register_latest_error_code = NULL WHERE topic_id = $2',
                    PROCESSED,
                    row["topic_id"],
                )
                print(f"{row['topic_id']}: registered at the hub")
        await asyncio.sleep(pause)
    print("FAIL: topics were still being reset to a failed registration")
    return 1


async def run():
    import asyncpg
    import httpx

    hub = os.environ.get("REGISTRY_CORE_WEBSUB_BASE_URL", "").rstrip("/")
    prefix = "REGISTRY_STAFF_PORTAL_API_DB_"
    required = ("HOSTNAME", "DBNAME", "USERNAME", "PASSWORD")
    if not hub or not all(os.environ.get(prefix + key) for key in required):
        raise RuntimeError("required hub or database configuration is missing")
    connection = await asyncpg.connect(
        host=os.environ[prefix + "HOSTNAME"],
        port=int(os.environ.get(prefix + "PORT", "5432")),
        database=os.environ[prefix + "DBNAME"],
        user=os.environ[prefix + "USERNAME"],
        password=os.environ[prefix + "PASSWORD"],
        timeout=15,
        command_timeout=15,
    )
    try:
        async with httpx.AsyncClient(timeout=30) as client:

            async def register(topic):
                response = await client.post(
                    f"{hub}/hub/", data={"hub.mode": "register", "hub.topic": topic}
                )
                hub_accepts(response.status_code, response.text)

            return await settle(connection, register)
    finally:
        await connection.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
