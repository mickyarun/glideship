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

"""A production bug gets its BUD from the feature it was filed against.

The BUD is the released BUD behind the feature: the one that authored it
(``source_ref = "BUD-NNN"``) or one linked through ``bud_feature_link``.
Unreleased BUDs and other orgs' BUDs never count. The model is faked.
"""

from __future__ import annotations

import uuid

import pytest

from app.models.bud import BUDStatus
from app.models.bud_feature_link import BUDFeatureLink
from app.models.bug import BugType
from tests.integration.bug_linker_support import ANCHOR, BUD_BELOW, FEATURE_BELOW, embed_as, link
from tests.integration.scan_features_bugs_support import Factory, new_bud, new_feature, new_org

pytestmark = pytest.mark.integration

FAR = [0.0, 1.0, *([0.0] * 382)]


async def _touch(factory: Factory, bud: uuid.UUID, feature: uuid.UUID) -> None:
    """Record that ``bud`` changed ``feature``."""
    async with factory() as db:
        db.add(BUDFeatureLink(bud_id=bud, feature_id=feature))
        await db.commit()


async def test_a_bug_on_a_bud_authored_feature_goes_to_that_bud(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    bud = await new_bud(pg_session_factory, org, 7, status=BUDStatus.CLOSED)
    feature = await new_feature(
        pg_session_factory, org, "Checkout", source="bud", source_ref="BUD-007"
    )
    embed_as(monkeypatch, ANCHOR)

    _, stored = await link(
        pg_session_factory, org, bug_type=BugType.PRODUCTION, feature_id=feature
    )

    assert stored.bud_id == bud
    assert stored.feature_id == feature
    assert stored.embedding is not None


async def test_the_linked_bud_closest_to_the_bug_wins(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    feature = await new_feature(pg_session_factory, org, "Checkout")
    near = await new_bud(pg_session_factory, org, 1, status=BUDStatus.PROD, embedding=BUD_BELOW)
    far = await new_bud(pg_session_factory, org, 2, status=BUDStatus.CLOSED, embedding=FAR)
    for bud in (near, far):
        await _touch(pg_session_factory, bud, feature)
    embed_as(monkeypatch, ANCHOR)

    _, stored = await link(
        pg_session_factory, org, bug_type=BugType.PRODUCTION, feature_id=feature
    )

    assert stored.bud_id == near


async def test_a_feature_matched_by_the_linker_also_brings_its_bud(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    feature = await new_feature(pg_session_factory, org, "Checkout", embedding=ANCHOR)
    bud = await new_bud(pg_session_factory, org, 3, status=BUDStatus.UAT)
    await _touch(pg_session_factory, bud, feature)
    embed_as(monkeypatch, FEATURE_BELOW)

    match, stored = await link(pg_session_factory, org, bug_type=BugType.PRODUCTION)

    assert getattr(match, "id", None) == feature
    assert stored.feature_id == feature
    assert stored.bud_id == bud


@pytest.mark.parametrize("status", [BUDStatus.DEVELOPMENT, BUDStatus.TESTING, BUDStatus.DISCARDED])
async def test_an_unreleased_bud_never_takes_a_production_bug(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch, status: BUDStatus
) -> None:
    org = await new_org(pg_session_factory)
    feature = await new_feature(pg_session_factory, org, "Checkout")
    bud = await new_bud(pg_session_factory, org, 4, status=status, embedding=ANCHOR)
    await _touch(pg_session_factory, bud, feature)
    embed_as(monkeypatch, ANCHOR)

    _, stored = await link(
        pg_session_factory, org, bug_type=BugType.PRODUCTION, feature_id=feature
    )

    assert stored.bud_id is None


async def test_another_orgs_bud_with_the_same_number_is_ignored(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    other = await new_org(pg_session_factory)
    await new_bud(pg_session_factory, other, 9, status=BUDStatus.CLOSED)
    feature = await new_feature(
        pg_session_factory, org, "Checkout", source="bud", source_ref="BUD-009"
    )
    embed_as(monkeypatch, ANCHOR)

    _, stored = await link(
        pg_session_factory, org, bug_type=BugType.PRODUCTION, feature_id=feature
    )

    assert stored.bud_id is None


async def test_a_bud_set_by_hand_is_kept(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    feature = await new_feature(pg_session_factory, org, "Checkout")
    chosen = await new_bud(pg_session_factory, org, 5, status=BUDStatus.CLOSED)
    other = await new_bud(pg_session_factory, org, 6, status=BUDStatus.CLOSED)
    await _touch(pg_session_factory, other, feature)
    embed_as(monkeypatch, ANCHOR)

    _, stored = await link(
        pg_session_factory,
        org,
        bug_type=BugType.PRODUCTION,
        feature_id=feature,
        bud_id=chosen,
    )

    assert stored.bud_id == chosen
    assert stored.embedding is not None


async def test_a_bug_filed_on_a_bud_gets_no_guessed_feature(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    await new_feature(pg_session_factory, org, "Checkout", embedding=ANCHOR)
    chosen = await new_bud(pg_session_factory, org, 8, status=BUDStatus.UAT)
    embed_as(monkeypatch, FEATURE_BELOW)

    match, stored = await link(pg_session_factory, org, bug_type=BugType.PRODUCTION, bud_id=chosen)

    assert match is None
    assert stored.feature_id is None
    assert stored.bud_id == chosen


async def test_a_model_failure_still_links_the_features_bud(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    bud = await new_bud(pg_session_factory, org, 7, status=BUDStatus.CLOSED)
    feature = await new_feature(
        pg_session_factory, org, "Checkout", source="bud", source_ref="BUD-007"
    )
    embed_as(monkeypatch, RuntimeError("model down"))

    _, stored = await link(
        pg_session_factory, org, bug_type=BugType.PRODUCTION, feature_id=feature
    )

    assert stored.bud_id == bud
    assert stored.embedding is None
