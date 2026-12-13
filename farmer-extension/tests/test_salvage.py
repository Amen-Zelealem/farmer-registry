"""A refused answer is left out; the rest of its section is still saved."""
import asyncio

from openg2p_registry_farmer_extension.register_domain.services.salvage import salvage


def run(rows, accepts):
    async def attempt(candidate):
        return accepts(candidate)

    return asyncio.run(salvage(rows, attempt))


def test_only_the_refused_answer_is_dropped():
    rows = [{"edit_action": "ADD", "rid": "word", "fan": "1234", "consent": True}]
    kept, dropped = run(rows, lambda c: all(r.get("rid") != "word" for r in c))
    assert kept == [{"edit_action": "ADD", "fan": "1234", "consent": True}]
    assert dropped == {"rid"}


def test_a_refused_row_does_not_take_the_other_rows_with_it():
    rows = [{"commodity": "wheat"}, {"commodity": "nonsense"}, {"commodity": "teff"}]
    kept, dropped = run(rows, lambda c: all(r.get("commodity") != "nonsense" for r in c))
    assert kept == [{"commodity": "wheat"}, {"commodity": "teff"}]
    assert dropped == {"commodity"}


def test_nothing_is_kept_when_no_answer_is_accepted():
    assert run([{"rid": "word"}], lambda c: False) == ([], {"rid"})
