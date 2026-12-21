"""The languages a visitor can pick on the page.

One speech model per language: a model that listens for ten languages at once misheard plain
English in our tests ("Please add a contact" became "Who's out of contact?").
"""

from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    greeting: str


LANGUAGES = {
    language.code: language
    for language in (
        Language(
            "en",
            "English",
            "Hi, I'm an AI guide for EspoCRM. We can create a contact together while you watch. "
            "This demo is public, so please use a made-up person. Who should we add?",
        ),
        Language(
            "de",
            "German",
            "Hallo, ich bin ein KI-Guide für EspoCRM. Wir legen zusammen einen Kontakt an, und Sie "
            "schauen dabei zu. Die Demo ist öffentlich, also nehmen Sie bitte eine erfundene Person. "
            "Wen sollen wir anlegen?",
        ),
        Language(
            "fr",
            "French",
            "Bonjour, je suis un guide IA pour EspoCRM. Nous pouvons créer un contact ensemble "
            "pendant que vous regardez. Cette démo est publique, alors choisissez une personne "
            "inventée. Qui voulez-vous ajouter ?",
        ),
        Language(
            "uk",
            "Ukrainian",
            "Вітаю, я ШІ-гід по EspoCRM. Ми можемо разом створити контакт, а ви дивитиметеся на "
            "екран. Це публічне демо, тому візьміть, будь ласка, вигадану людину. Кого додамо?",
        ),
    )
}
DEFAULT = LANGUAGES["en"]


def from_metadata(metadata: str) -> Language:
    """Read the page's choice. It comes from outside, so anything unexpected means English."""
    try:
        return LANGUAGES[json.loads(metadata)["language"]]
    except (ValueError, KeyError, TypeError):
        return DEFAULT
