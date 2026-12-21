"""Whole conversations: a scripted model, the real tools, a real browser and a real EspoCRM."""

import asyncio

import pytest
from livekit.agents import AgentSession

from guide import CrmGuide, GuideState
from main import track_visitor
from scripted import ScriptedLLM, call, say


class Conversation:
    def __init__(self, crm, *steps):
        self.events = []
        self.crm = crm
        self.llm = ScriptedLLM(*steps)
        self.session = AgentSession(
            llm=self.llm, vad=None, userdata=GuideState(crm=crm, notify=self._notify), max_tool_steps=8
        )
        track_visitor(self.session)

    async def _notify(self, event):
        self.events.append(event)

    async def __aenter__(self):
        await self.session.start(agent=CrmGuide())
        return self

    async def __aexit__(self, *_):
        await self.session.aclose()

    async def visitor(self, text):
        await self.session.run(user_input=text)

    def results(self):
        return [item.output for item in self.session.history.items if item.type == "function_call_output"]


def fill(**values):
    return call("fill_fields", "Typing now.", fields=[{"field": k, "value": v} for k, v in values.items()])


async def wait_for(condition, seconds=20):
    async with asyncio.timeout(seconds):
        while not await condition():
            await asyncio.sleep(0.02)


async def test_from_empty_form_to_checked_record(crm, surname):
    async with Conversation(
        crm,
        call("open_contact_form", "Let me open the form."),
        fill(first_name="Maya", last_name=surname),
        call("read_back_form"),
        say("Maya, shall I save?"),
        call("save_contact", "Saving."),
        say("Saved."),
    ) as talk:
        await talk.visitor(f"Add Maya {surname}")
        await talk.visitor("Yes, save it")
        assert talk.results()[-1].startswith("SAVED. ")
        assert surname in talk.results()[-1]
        assert talk.events == [{"type": "saved", "url": crm.page.url}]


async def test_the_model_cannot_save_before_the_visitor_agrees(crm, surname):
    async with Conversation(
        crm,
        call("open_contact_form"),
        fill(last_name=surname),
        call("save_contact"),
        call("read_back_form"),
        call("save_contact"),
        say("Shall I save?"),
    ) as talk:
        await talk.visitor(f"Add {surname}")
        assert "has not heard the form" in talk.results()[2]
        assert "has not answered yet" in talk.results()[4]
        assert await crm.is_editing() and talk.events == []


async def test_a_change_after_the_read_back_must_be_confirmed_again(crm, surname):
    async with Conversation(
        crm,
        call("open_contact_form"),
        fill(first_name="Maya", last_name=surname),
        call("read_back_form"),
        say("Shall I save?"),
        fill(first_name="Mia"),
        call("save_contact"),
        say("I changed it to Mia. Shall I save?"),
    ) as talk:
        await talk.visitor(f"Add Maya {surname}")
        await talk.visitor("It is Mia, save it")
        assert "changed after the last read-back" in talk.results()[-1]
        assert await crm.is_editing()


async def test_interrupted_while_typing_then_corrected(crm, surname):
    async with Conversation(
        crm,
        call("open_contact_form"),
        fill(first_name="Maximiliana Alexandria", last_name=surname, city="Lisbon"),
        fill(first_name="Mia", last_name=surname),
        call("read_back_form"),
        say("Shall I save?"),
    ) as talk:
        first = asyncio.create_task(talk.visitor(f"Add Maximiliana Alexandria {surname}"))

        async def typing():
            return await crm.is_editing() and len(await crm.read_field("first_name")) > 3

        await wait_for(typing)
        await talk.session.interrupt()
        await asyncio.gather(first, return_exceptions=True)
        report = next(r for r in talk.results() if r.startswith("INTERRUPTED"))
        assert "Entered: no values. Not entered: first_name, last_name, city." in report
        assert await crm.read_form() == {}

        await talk.visitor("Sorry, just Mia, and no city")
        # The model must see the truth about the stopped step before it continues.
        seen = [i.output for i in talk.llm.contexts[2].items if i.type == "function_call_output"]
        assert any(output.startswith("INTERRUPTED") for output in seen)
        assert await crm.read_form() == {"first_name": "Mia", "last_name": surname}


async def test_a_read_back_cut_off_by_the_visitor_does_not_count(crm, surname):
    """Claude often calls fill_fields and read_back_form together. Stopping the first stops both."""
    both = fill(last_name=surname, first_name="Maximiliana Alexandria")
    both["calls"].append(("read_back_form", {}))
    async with Conversation(
        crm, call("open_contact_form"), both, call("save_contact"), say("Shall I read it to you?")
    ) as talk:
        first = asyncio.create_task(talk.visitor(f"Add Maximiliana Alexandria {surname}"))

        async def typing():
            return await crm.is_editing() and len(await crm.read_field("first_name")) > 3

        await wait_for(typing)
        await talk.session.interrupt()
        await asyncio.gather(first, return_exceptions=True)
        await talk.visitor("Stop, one second")
        assert "has not heard the form" in talk.results()[-1]
        assert await crm.is_editing() and talk.events == []


async def test_corrected_after_saving(crm, surname):
    async with Conversation(
        crm,
        call("open_contact_form"),
        fill(first_name="Maya", last_name=surname),
        call("read_back_form"),
        say("Shall I save?"),
        call("save_contact"),
        say("Saved."),
        call("edit_saved_contact"),
        fill(first_name="Mia"),
        call("read_back_form"),
        say("Now Mia. Save?"),
        call("save_contact"),
        say("Corrected."),
    ) as talk:
        await talk.visitor(f"Add Maya {surname}")
        await talk.visitor("Yes")
        await talk.visitor("Actually her name is Mia")
        await talk.visitor("Yes")
        assert talk.results()[-1].startswith("SAVED. ") and "Mia" in talk.results()[-1]
        assert talk.events[0] == talk.events[1], "the correction must not create a second record"


async def test_a_duplicate_waits_for_the_visitors_decision(crm, surname):
    await crm.open_new_contact()
    await crm.set_field("last_name", surname)
    await crm.save()
    async with Conversation(
        crm,
        call("open_contact_form"),
        fill(last_name=surname),
        call("read_back_form"),
        say("Shall I save?"),
        call("save_contact"),
        call("answer_duplicate_warning", create_anyway=True),
        say("There is one already. Create anyway?"),
        call("answer_duplicate_warning", create_anyway=False),
        say("Left as it was."),
    ) as talk:
        await talk.visitor(f"Add {surname}")
        await talk.visitor("Yes")
        assert "NOT SAVED YET" in talk.results()[-2]
        assert "wait for an answer" in talk.results()[-1]
        await talk.visitor("No, leave it")
        assert "No second contact was created" in talk.results()[-1]
        assert talk.events == []
        assert await crm.read_form() == {"last_name": surname}, "the values must survive"


async def test_a_refused_form_is_not_called_saved(crm):
    async with Conversation(
        crm,
        call("open_contact_form"),
        fill(first_name="Maya", email="maya at example"),
        call("read_back_form"),
        say("Shall I save?"),
        call("save_contact"),
        say("It was not saved."),
    ) as talk:
        await talk.visitor("Add Maya")
        assert "last name is missing" in talk.results()[2]
        await talk.visitor("Yes")
        assert talk.results()[-1].startswith("NOT SAVED.")
        assert talk.events == []


async def test_a_crash_in_the_browser_is_never_reported_as_success(crm):
    async with Conversation(crm, call("open_contact_form"), say("Something went wrong.")) as talk:
        await crm.page.close()
        await talk.visitor("Add someone")
        assert "Do not say it succeeded" in talk.results()[-1]


@pytest.mark.parametrize("count", [2])
async def test_visitors_do_not_disturb_each_other(crm, surname, count):
    from crm import Crm

    browser = crm.page.context.browser
    pages = [await browser.new_page(viewport={"width": 1280, "height": 800}) for _ in range(count)]
    crms = [Crm(page, crm.base_url) for page in pages]
    await asyncio.gather(*(c.sign_in("admin", "devadmin") for c in crms))

    async def visit(one, name):
        async with Conversation(
            one,
            call("open_contact_form"),
            fill(first_name=name, last_name=surname + name),
            call("read_back_form"),
            say("Save?"),
            call("save_contact"),
            say("Saved."),
        ) as talk:
            await talk.visitor("Add")
            await talk.visitor("Yes")
            return talk.results()[-1]

    results = await asyncio.gather(*(visit(c, f"Guest{i}") for i, c in enumerate(crms)))
    for i, result in enumerate(results):
        assert result.startswith("SAVED. ") and f"Guest{i}" in result
