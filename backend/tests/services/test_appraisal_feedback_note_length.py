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

"""A manager's feedback notes take up to the limit, and no more."""

import pytest
from pydantic import ValidationError

from app.schemas.appraisal_feedback import FEEDBACK_NOTE_MAX, FeedbackBody


def test_notes_up_to_the_limit_are_kept() -> None:
    long = "x" * FEEDBACK_NOTE_MAX
    body = FeedbackBody(keep=long, try_next=long)
    assert len(body.keep) == len(body.try_next) == FEEDBACK_NOTE_MAX


def test_the_limit_is_well_past_a_paragraph() -> None:
    assert FEEDBACK_NOTE_MAX >= 2000


@pytest.mark.parametrize("field", ["keep", "try_next"])
def test_a_note_over_the_limit_is_refused(field: str) -> None:
    with pytest.raises(ValidationError):
        FeedbackBody(**{field: "x" * (FEEDBACK_NOTE_MAX + 1)})
