import json

import pytest

from guide import CrmGuide
from languages import DEFAULT, LANGUAGES, from_metadata


@pytest.mark.parametrize("code", LANGUAGES)
def test_the_visitors_choice_is_used(code):
    assert from_metadata(json.dumps({"language": code})).code == code


@pytest.mark.parametrize("metadata", ["", "not json", "[]", "null", "{}", '{"language": "xx"}', '{"language": []}'])
def test_anything_else_means_english(metadata):
    assert from_metadata(metadata) is DEFAULT


def test_the_guide_stays_in_the_chosen_language():
    """Speech recognition and the voice are set up for one language, so a switch would fail."""
    instructions = CrmGuide(LANGUAGES["de"]).instructions
    assert "Always speak German" in instructions
    assert "start page" in instructions
