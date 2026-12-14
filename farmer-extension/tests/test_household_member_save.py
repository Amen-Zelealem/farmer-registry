"""The save check of the members table (g2p_register_domain_service_household_member).

A farmer's form applies no head rule, as in Gen1: a farmer who answered No to
Household Head lists the other members without any of them marked as the head.
The Household register's own intake still requires a head when it is submitted
(household_submission_validation)."""

import asyncio

import pytest

pytest.importorskip("openg2p_registry_core")

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_farmer_extension.register_domain.services.g2p_register_domain_service_household_member import (
    G2PRegisterDomainServiceHouseholdMember,
)


def _member(relationship="Wife - Head", head=False):
    return {"first_name": "Almaz", "gender": "FEMALE", "is_head": head, "relationship_to_the_head": relationship}


def _save(members):
    async def run():
        service = G2PRegisterDomainServiceHouseholdMember()
        await service.validate_domain_attributes(members)
        await service.validate_intake_parent_link(members[0], None, None)

    asyncio.run(run())


def test_members_without_a_head_are_saved():
    _save([_member(), _member("Son")])


def test_two_heads_are_still_refused():
    with pytest.raises(G2PRegistryException) as error:
        _save([_member(None, head=True), _member(None, head=True)])
    assert "Only one household member" in error.value.message


def test_a_member_who_is_not_the_head_still_needs_a_relationship():
    with pytest.raises(G2PRegistryException) as error:
        _save([_member(None)])
    assert "relationship_to_the_head is required" in error.value.message
