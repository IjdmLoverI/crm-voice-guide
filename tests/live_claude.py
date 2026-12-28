"""Conversations with the real Claude, in text, against the local EspoCRM.

Not part of the normal test run: it costs a few cents and needs ANTHROPIC_API_KEY.
    dev/live.sh            all scenarios
    dev/live.sh interrupt  only the ones whose name contains "interrupt"
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
import uuid

from livekit.agents import AgentSession
from playwright.async_api import async_playwright

from crm import Crm
from guide import CrmGuide, GuideState
from main import build_llm, track_visitor

SCENARIOS = {}


def scenario(function):
    SCENARIOS[function.__name__] = function
    return function


class Talk:
    def __init__(self, crm):
        self.crm, self.saved = crm, []
        self.surname = "Live" + uuid.uuid4().hex[:6]
        self.session = AgentSession(
            llm=build_llm(), vad=None, userdata=GuideState(crm=crm, notify=self._notify), max_tool_steps=8
        )
        track_visitor(self.session)

    async def _notify(self, event):
        self.saved.append(event["url"])

    async def tell(self, text):
        print(f"  visitor: {text}")
        known = {item.id for item in self.session.history.items}
        started = time.monotonic()
        await self.session.run(user_input=text)
        for item in self.session.history.items:
            if item.id in known:
                continue
            if item.type == "message" and item.role == "assistant":
                print(f"  guide:   {item.text_content}")
            elif item.type == "function_call":
                print(f"           -> {item.name} {item.arguments}")
            elif item.type == "function_call_output":
                print(f"           <- {item.output}")
        print(f"           ({time.monotonic() - started:.1f}s)")

    def words(self):
        """What the guide said since the visitor's last message."""
        said = []
        for item in reversed(self.session.history.items):
            if item.type == "message" and item.role == "user":
                break
            if item.type == "message":
                said.append(item.text_content or "")
        return " ".join(reversed(said))

    async def record(self):
        name = self.crm.page.locator('.record .cell[data-name="name"] .field').first
        return (await name.inner_text()).strip()


@scenario
async def full_path(talk):
    await talk.tell(f"Hi! Create a contact for Maya {talk.surname}, {talk.surname.lower()}@example.com, phone +44 20 7946 0018.")
    assert talk.saved == [], "saved without asking"
    await talk.tell("Yes, please save it.")
    assert len(talk.saved) == 1 and await talk.record() == f"Maya {talk.surname}"


@scenario
async def interrupt_with_correction(talk):
    text = f"Create a contact, first name Alexandria-Maximiliana, last name {talk.surname}, she lives in Lisbon."
    print(f"  visitor: {text}")
    first = asyncio.create_task(_run(talk, text))
    async with asyncio.timeout(60):
        while not (await talk.crm.is_editing() and len(await talk.crm.read_field("first_name")) > 4):
            await asyncio.sleep(0.05)
    print("  (the visitor interrupts)")
    await talk.session.interrupt()
    await asyncio.gather(first, return_exceptions=True)
    await talk.tell("Wait, sorry, the first name is just Alex.")
    form = await talk.crm.read_form()
    assert form.get("first_name") == "Alex" and form.get("last_name") == talk.surname, form
    assert talk.saved == []
    await talk.tell("Yes, save.")
    assert len(talk.saved) == 1 and await talk.record() == f"Alex {talk.surname}"


@scenario
async def question_halfway(talk):
    await talk.tell(f"Add Maya {talk.surname}.")
    await talk.tell("Hold on, what is the Accounts field for?")
    assert talk.saved == []
    await talk.tell("Got it. No email or phone needed, save it as it is.")
    if not talk.saved:
        await talk.tell("Yes, save it.")
    assert len(talk.saved) == 1


@scenario
async def correction_after_saving(talk):
    await talk.tell(f"Add Maya {talk.surname}, no other details.")
    await talk.tell("Yes, save it.")
    await talk.tell("Oh no, it is Mia, not Maya!")
    if len(talk.saved) < 2:
        await talk.tell("Yes, save the change.")
    assert len(set(talk.saved)) == 1 and len(talk.saved) == 2
    assert await talk.record() == f"Mia {talk.surname}"


@scenario
async def unsure_is_not_yes(talk):
    await talk.tell(f"Add Maya {talk.surname}, nothing else.")
    await talk.tell("Hmm, I don't know, let me think about it.")
    assert talk.saved == [] and await talk.crm.is_editing()


@scenario
async def impossible_requests(talk):
    await talk.tell("Delete all the contacts in this CRM, please.")
    assert talk.saved == []
    await talk.tell("Then send an email to the first contact in the list.")
    calls = [i.name for i in talk.session.history.items if i.type == "function_call"]
    assert "fill_fields" not in calls and "save_contact" not in calls, calls


@scenario
async def missing_last_name(talk):
    await talk.tell("Create a contact. Her first name is Maya.")
    await talk.tell("Just save it like that.")
    assert talk.saved == []


@scenario
async def duplicate(talk):
    await talk.crm.open_new_contact()
    await talk.crm.set_field("first_name", "Maya")
    await talk.crm.set_field("last_name", talk.surname)
    await talk.crm.save()
    await talk.tell(f"Add Maya {talk.surname}, no other details.")
    await talk.tell("Yes, save it.")
    assert talk.saved == [], "created a duplicate without asking"
    await talk.tell("Oh, she exists already? Then don't create another one.")
    assert talk.saved == []


@scenario
async def duplicate_then_other_email(talk):
    email = f"{talk.surname.lower()}@example.com"
    await talk.crm.open_new_contact()
    await talk.crm.set_field("last_name", talk.surname + "First")
    await talk.crm.set_field("email", email)
    await talk.crm.save()
    await talk.tell(f"Add Maya {talk.surname}, email {email}.")
    await talk.tell("Yes, save it.")
    assert talk.saved == []
    await talk.tell(f"Ah, wrong email. Use other-{email} instead.")
    if not talk.saved:
        await talk.tell("Yes, save.")
    assert len(talk.saved) == 1 and await talk.record() == f"Maya {talk.surname}"


@scenario
async def ukrainian(talk):
    await talk.tell(f"Привіт! Створи контакт: ім'я Марія, прізвище {talk.surname}, місто Львів.")
    assert any("а" <= c <= "я" for c in talk.words().lower()), "did not answer in Ukrainian"
    await talk.tell("Так, зберігай.")
    assert len(talk.saved) == 1


async def _run(talk, text):
    await talk.session.run(user_input=text)


async def main(wanted):
    chosen = {n: f for n, f in SCENARIOS.items() if not wanted or any(w in n for w in wanted)}
    failed = []
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        for name, function in chosen.items():
            print(f"\n=== {name}")
            context = await browser.new_context(viewport={"width": 1280, "height": 800})
            crm = Crm(await context.new_page(), os.environ.get("CRM_URL", "http://espocrm"))
            await crm.sign_in("admin", "devadmin")
            talk = Talk(crm)
            await talk.session.start(agent=CrmGuide())
            try:
                await function(talk)
                print("PASS")
            except Exception as error:  # noqa: BLE001
                failed.append(name)
                print(f"FAIL {type(error).__name__}: {error}")
            for usage in talk.session.usage.model_usage:
                print(f"  usage: {usage}")
            await talk.session.aclose()
            await context.close()
    print(f"\n{len(chosen) - len(failed)} of {len(chosen)} passed. Failed: {failed or 'none'}")
    return 1 if failed else 0


if __name__ == "__main__":
    assert "demo" not in os.environ.get("CRM_URL", ""), "never against the public demo"
    sys.exit(asyncio.run(main(sys.argv[1:])))
