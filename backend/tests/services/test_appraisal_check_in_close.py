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

"""When an open check-in closes (pure)."""

import uuid
from datetime import UTC, date, datetime

from app.models.appraisal_check_in import AppraisalCheckIn
from app.models.appraisal_enums import CycleStatus
from app.services.appraisals.check_in_lifecycle import should_close
from tests.integration.appraisal_support import cycle_row

SENT = datetime(2026, 11, 20, tzinfo=UTC)


def _october(due_on: date | None, sent_at: datetime | None = SENT) -> AppraisalCheckIn:
    return AppraisalCheckIn(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        due_on=due_on,
        sent_at=sent_at,
    )


def test_a_late_opened_check_in_keeps_its_window_when_the_next_month_opens() -> None:
    # The cycle opened on 16 Nov, so October was due 2 Dec; November opened on 1 Dec.
    cycle = cycle_row(uuid.uuid4(), status=CycleStatus.ACTIVE)
    october = _october(date(2026, 12, 2))
    assert not should_close(cycle, october, True, date(2026, 12, 1))
    assert not should_close(cycle, october, True, date(2026, 12, 2))
    assert should_close(cycle, october, True, date(2026, 12, 3))


def test_a_sent_one_stays_open_past_its_due_date_until_a_newer_one_opens() -> None:
    cycle = cycle_row(uuid.uuid4(), status=CycleStatus.ACTIVE)
    october = _october(date(2026, 11, 6))
    assert not should_close(cycle, october, False, date(2026, 11, 20))
    assert should_close(cycle, october, True, date(2026, 12, 1))


def test_an_unsent_one_stays_open_until_the_self_review_is_due() -> None:
    cycle = cycle_row(uuid.uuid4(), status=CycleStatus.ACTIVE)
    october = _october(date(2026, 12, 2), sent_at=None)
    assert not should_close(cycle, october, True, date(2026, 12, 16))
    assert not should_close(cycle, october, True, date(2027, 1, 6))
    assert should_close(cycle, october, True, cycle.self_due)


def test_one_without_a_due_date_closes_when_a_newer_one_opens() -> None:
    cycle = cycle_row(uuid.uuid4(), status=CycleStatus.ACTIVE)
    assert should_close(cycle, _october(None), True, date(2026, 12, 1))
    assert not should_close(cycle, _october(None), False, date(2026, 12, 1))


def test_a_closed_cycle_closes_everything() -> None:
    cycle = cycle_row(uuid.uuid4(), status=CycleStatus.CLOSED)
    assert should_close(cycle, _october(date(2027, 1, 1), sent_at=None), False, date(2026, 12, 1))


def test_the_last_one_closes_once_the_self_review_is_due() -> None:
    cycle = cycle_row(uuid.uuid4(), status=CycleStatus.ACTIVE)
    december = AppraisalCheckIn(
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31), due_on=date(2027, 1, 8)
    )
    assert not should_close(cycle, december, False, date(2027, 1, 6))
    assert should_close(cycle, december, False, cycle.self_due)
