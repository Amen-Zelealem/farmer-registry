"""Save what an ingested section holds when one of its answers is refused.

A rule refuses a whole save, so the answers beside the refused one were lost
with it (a bad RID took the valid Fayda ID). The rows are retried one at a
time, and a refused row one answer at a time, keeping what is accepted.
"""

# Row keys that say what to do with the row, not answers.
_TECHNICAL = ("internal_record_id", "link_internal_record_id", "edit_action", "submission_id")


async def salvage(rows: list[dict], attempt) -> tuple[list[dict], set[str]]:
    """(the rows to save, the names of the answers left out).

    `attempt(rows)` says whether a save of exactly those rows is accepted, and
    must leave nothing behind.
    """
    kept: list[dict] = []
    dropped: set[str] = set()
    for row in rows:
        if await attempt(kept + [row]):
            kept.append(row)
            continue
        accepted = {key: value for key, value in row.items() if key in _TECHNICAL}
        answered = False
        for key, value in row.items():
            if key in _TECHNICAL:
                continue
            if await attempt(kept + [{**accepted, key: value}]):
                accepted[key] = value
                answered = True
            else:
                dropped.add(key)
        if answered:
            kept.append(accepted)
    return kept, dropped
