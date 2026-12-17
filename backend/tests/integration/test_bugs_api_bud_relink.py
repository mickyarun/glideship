# Copyright 2025-2026 Arun Rajkumar
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""The bug API keeps a production bug's BUD in step with its feature.

Moving a bug to another feature moves a BUD that came from the old
feature. A BUD picked by hand stays. A failed lookup while filing a bug
never loses the bug. The model is faked.
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import bugs as bugs_api
from app.models.bud import BUDStatus
from app.models.bug import Bug
from tests.integration.bug_linker_support import ANCHOR, embed_as
from tests.integration.scan_features_bugs_support import (
    Factory,
    as_user,
    new_bud,
    new_feature,
    new_member,
    new_org,
)

pytestmark = pytest.mark.integration


async def _file(
    client: AsyncClient, me: uuid.UUID, org: uuid.UUID, **links: str
) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/bugs",
        json={"title": "Pay does nothing", "bugType": "production", **links},
        headers=as_user(me, org),
    )
    assert resp.status_code == 201, resp.text
    body: dict[str, str] = resp.json()
    return body


async def test_moving_a_bug_to_another_feature_moves_its_bud(
    client: AsyncClient, pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    me = await new_member(pg_session_factory, org, "manager")
    old_bud = await new_bud(pg_session_factory, org, 1, status=BUDStatus.CLOSED)
    new_bud_id = await new_bud(pg_session_factory, org, 2, status=BUDStatus.PROD)
    old = await new_feature(pg_session_factory, org, "Old", source="bud", source_ref="BUD-001")
    new = await new_feature(pg_session_factory, org, "New", source="bud", source_ref="BUD-002")
    embed_as(monkeypatch, ANCHOR)
    bug = await _file(client, me, org, featureId=str(old))
    assert bug["budId"] == str(old_bud)

    resp = await client.patch(
        f"/api/v1/bugs/{bug['id']}", json={"featureId": str(new)}, headers=as_user(me, org)
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["budId"] == str(new_bud_id)


async def test_a_bud_picked_by_hand_stays_when_the_feature_changes(
    client: AsyncClient, pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    me = await new_member(pg_session_factory, org, "manager")
    chosen = await new_bud(pg_session_factory, org, 3, status=BUDStatus.CLOSED)
    await new_bud(pg_session_factory, org, 4, status=BUDStatus.CLOSED)
    old = await new_feature(pg_session_factory, org, "Old")
    new = await new_feature(pg_session_factory, org, "New", source="bud", source_ref="BUD-004")
    embed_as(monkeypatch, ANCHOR)
    bug = await _file(client, me, org, featureId=str(old), budId=str(chosen))

    resp = await client.patch(
        f"/api/v1/bugs/{bug['id']}", json={"featureId": str(new)}, headers=as_user(me, org)
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["budId"] == str(chosen)


async def test_a_failed_lookup_still_saves_the_bug(
    client: AsyncClient, pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    me = await new_member(pg_session_factory, org, "manager")

    async def _broken(db: AsyncSession, org_id: uuid.UUID, bug: Bug) -> None:
        await db.execute(text("SELECT 1/0"))

    monkeypatch.setattr(bugs_api, "embed_and_link_bug", _broken)

    bug = await _file(client, me, org)

    async with pg_session_factory() as db:
        assert await db.get(Bug, uuid.UUID(bug["id"])) is not None
