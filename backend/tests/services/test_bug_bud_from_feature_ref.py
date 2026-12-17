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

"""Reading the authoring BUD's number off a feature."""

from __future__ import annotations

import pytest

from app.models.feature import Feature
from app.services.bug_bud_from_feature import own_bud_number


@pytest.mark.parametrize(
    ("source", "ref", "expected"),
    [
        ("bud", "BUD-007", 7),
        ("bud", "BUD-1042", 1042),
        ("bud", "slack_triage", None),
        ("bud", None, None),
        ("scan", "BUD-007", None),
        (None, None, None),
    ],
)
def test_own_bud_number(source: str | None, ref: str | None, expected: int | None) -> None:
    feature = Feature(feature_title="Checkout", source=source, source_ref=ref)
    assert own_bud_number(feature) == expected
