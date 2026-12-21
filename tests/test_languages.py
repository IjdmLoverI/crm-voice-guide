import json

import pytest

from languages import DEFAULT, LANGUAGES, from_metadata


@pytest.mark.parametrize("code", LANGUAGES)
def test_the_visitors_choice_is_used(code):
    assert from_metadata(json.dumps({"language": code})).code == code


@pytest.mark.parametrize("metadata", ["", "not json", "[]", "null", "{}", '{"language": "xx"}', '{"language": []}'])
def test_anything_else_means_english(metadata):
    assert from_metadata(metadata) is DEFAULT
