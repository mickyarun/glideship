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

"""The one-off bug-link backfill.

It embeds bugs that have no embedding and gives production bugs the
released BUD behind their feature. It never guesses a link from text,
and a dry run leaves the database untouched. The model is faked.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.models.bud import BUDStatus
from app.models.bug import Bug, BugSeverity, BugType
from app.services import bug_link_backfill
from app.services.bug_link_backfill import backfill_org
from tests.integration.bug_linker_support import ANCHOR, BUD_BELOW
from tests.integration.scan_features_bugs_support import (
    Factory,
    new_bud,
    new_feature,
    new_member,
    new_org,
)

pytestmark = pytest.mark.integration


def _embed_as(monkeypatch: pytest.MonkeyPatch, vector: list[float] | Exception) -> None:
    async def _embed(text: str) -> list[float]:
        if isinstance(vector, Exception):
            raise vector
        return vector

    monkeypatch.setattr(bug_link_backfill, "embedding_service", SimpleNamespace(embed=_embed))


async def _bug(
    factory: Factory,
    org: uuid.UUID,
    number: int,
    *,
    bug_type: BugType,
    feature_id: uuid.UUID | None = None,
    bud_id: uuid.UUID | None = None,
    embedding: list[float] | None = None,
) -> uuid.UUID:
    reporter = await new_member(factory, org)
    async with factory() as db:
        bug = Bug(
            org_id=org,
            bug_number=number,
            title=f"Bug {number}",
            severity=BugSeverity.HIGH,
            bug_type=bug_type,
            feature_id=feature_id,
            bud_id=bud_id,
            embedding=embedding,
            reporter_id=reporter,
        )
        db.add(bug)
        await db.commit()
        return bug.id


async def _stored(factory: Factory, bug_id: uuid.UUID) -> Bug:
    async with factory() as db:
        bug = await db.get(Bug, bug_id)
    assert bug is not None
    return bug


Row = tuple[int, bool, int | None]


async def _run(factory: Factory, org: uuid.UUID, *, apply: bool) -> list[Row]:
    async with factory() as db:
        rows = await backfill_org(db, org, apply=apply)
    return [(r.bug_number, r.embedded, r.bud_number) for r in rows]


async def test_dry_run_lists_the_changes_and_writes_nothing(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    await new_bud(pg_session_factory, org, 5, status=BUDStatus.CLOSED)
    feature = await new_feature(
        pg_session_factory, org, "Checkout", source="bud", source_ref="BUD-005"
    )
    bug = await _bug(pg_session_factory, org, 1, bug_type=BugType.PRODUCTION, feature_id=feature)
    _embed_as(monkeypatch, ANCHOR)

    assert await _run(pg_session_factory, org, apply=False) == [(1, True, 5)]

    stored = await _stored(pg_session_factory, bug)
    assert stored.bud_id is None
    assert stored.embedding is None


async def test_apply_writes_the_same_changes_once(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    bud = await new_bud(pg_session_factory, org, 5, status=BUDStatus.CLOSED)
    feature = await new_feature(
        pg_session_factory, org, "Checkout", source="bud", source_ref="BUD-005"
    )
    bug = await _bug(pg_session_factory, org, 1, bug_type=BugType.PRODUCTION, feature_id=feature)
    _embed_as(monkeypatch, ANCHOR)

    assert await _run(pg_session_factory, org, apply=True) == [(1, True, 5)]
    stored = await _stored(pg_session_factory, bug)
    assert stored.bud_id == bud
    assert stored.embedding is not None

    assert await _run(pg_session_factory, org, apply=True) == []


async def test_an_embedded_bug_still_gets_its_bud(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    await new_bud(pg_session_factory, org, 9, status=BUDStatus.PROD)
    feature = await new_feature(
        pg_session_factory, org, "Search", source="bud", source_ref="BUD-009"
    )
    await _bug(
        pg_session_factory,
        org,
        1,
        bug_type=BugType.PRODUCTION,
        feature_id=feature,
        embedding=ANCHOR,
    )
    _embed_as(monkeypatch, RuntimeError("model must not run"))

    assert await _run(pg_session_factory, org, apply=True) == [(1, False, 9)]


async def test_no_link_is_guessed_from_text(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    await new_bud(pg_session_factory, org, 2, status=BUDStatus.CLOSED, embedding=BUD_BELOW)
    testing = await _bug(pg_session_factory, org, 1, bug_type=BugType.TESTING)
    prod = await _bug(pg_session_factory, org, 2, bug_type=BugType.PRODUCTION)
    _embed_as(monkeypatch, ANCHOR)

    assert await _run(pg_session_factory, org, apply=True) == [(1, True, None), (2, True, None)]
    for bug_id in (testing, prod):
        stored = await _stored(pg_session_factory, bug_id)
        assert stored.bud_id is None
        assert stored.feature_id is None


async def test_an_unreleased_bud_is_left_alone(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    await new_bud(pg_session_factory, org, 4, status=BUDStatus.DEVELOPMENT)
    feature = await new_feature(
        pg_session_factory, org, "Export", source="bud", source_ref="BUD-004"
    )
    await _bug(
        pg_session_factory,
        org,
        1,
        bug_type=BugType.PRODUCTION,
        feature_id=feature,
        embedding=ANCHOR,
    )
    _embed_as(monkeypatch, ANCHOR)

    assert await _run(pg_session_factory, org, apply=True) == []


async def test_a_failed_embedding_is_reported_and_skipped(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    bug = await _bug(pg_session_factory, org, 1, bug_type=BugType.TESTING)
    _embed_as(monkeypatch, RuntimeError("model down"))

    async with pg_session_factory() as db:
        rows = await backfill_org(db, org, apply=True)

    assert [(r.bug_number, r.embed_failed) for r in rows] == [(1, True)]
    assert (await _stored(pg_session_factory, bug)).embedding is None


async def test_a_failed_embedding_still_shows_the_bud_it_links(
    pg_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(pg_session_factory)
    await new_bud(pg_session_factory, org, 6, status=BUDStatus.CLOSED)
    feature = await new_feature(
        pg_session_factory, org, "Billing", source="bud", source_ref="BUD-006"
    )
    await _bug(pg_session_factory, org, 1, bug_type=BugType.PRODUCTION, feature_id=feature)
    _embed_as(monkeypatch, RuntimeError("model down"))

    async with pg_session_factory() as db:
        rows = await backfill_org(db, org, apply=False)

    assert [(r.embed_failed, r.bud_number) for r in rows] == [(True, 6)]
