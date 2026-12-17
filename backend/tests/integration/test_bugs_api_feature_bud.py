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

"""Filing a bug against a feature through the API fills in its BUD.

Bugs filed with a hand-picked link used to skip the linker and embed in a
background task that read the bug before the request committed it, so
most of them never got an embedding and none got a BUD.
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient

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


async def test_a_bug_filed_on_a_feature_gets_the_bud_and_an_embedding(
    client: AsyncClient, pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    me = await new_member(pg_session_factory, org, "manager")
    bud = await new_bud(pg_session_factory, org, 12, status=BUDStatus.CLOSED)
    feature = await new_feature(
        pg_session_factory, org, "Checkout", source="bud", source_ref="BUD-012"
    )
    embed_as(monkeypatch, ANCHOR)

    resp = await client.post(
        "/api/v1/bugs",
        json={"title": "Pay does nothing", "featureId": str(feature)},
        headers=as_user(me, org),
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["budId"] == str(bud)
    async with pg_session_factory() as db:
        stored = await db.get(Bug, uuid.UUID(resp.json()["id"]))
    assert stored is not None
    assert stored.bud_id == bud
    assert stored.embedding is not None
