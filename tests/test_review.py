"""Situations a visitor can create by changing their mind at an awkward moment."""

import asyncio
import time
from types import SimpleNamespace

from livekit.agents import AgentSession

import guide
from guide import GuideState
from scripted import call, say
from test_guide import Conversation, fill


async def test_the_name_can_be_changed_while_a_duplicate_warning_is_open(crm, surname):
    async with Conversation(
        crm,
        call("open_contact_form"), fill(first_name="Maya", last_name=surname), call("read_back_form"), say("Save?"),
        call("save_contact"), say("Saved."),
        call("open_contacts"), call("open_contact_form"),
        fill(first_name="Maya", last_name=surname), call("read_back_form"), say("Save?"),
        call("save_contact"), say("There is a similar one."),
        fill(last_name=surname + "b"), call("read_back_form"), say("Save?"),
        call("save_contact"), say("Saved."),
    ) as talk:
        for text in ("Add Maya", "Yes", "Another Maya", "Yes", f"No, change the last name to {surname}b", "Yes"):
            await talk.visitor(text)
        assert any("similar contact" in r for r in talk.results())
        assert talk.results()[-1].startswith("SAVED. ") and surname + "b" in talk.results()[-1]


async def test_leaving_a_filled_form_is_not_silent(crm, surname):
    async with Conversation(
        crm, call("open_contact_form"), fill(last_name=surname), call("open_contacts"), say("Here is the list."),
    ) as talk:
        await talk.visitor("Add someone, then show me the list")
        lost = not await crm.is_editing()
        assert not lost or "not saved" in talk.results()[-1].lower()


async def test_endless_background_noise_does_not_freeze_the_guide():
    ctx = SimpleNamespace(
        speech_handle=SimpleNamespace(interrupted=False), session=SimpleNamespace(user_state="speaking")
    )
    started = time.monotonic()
    await asyncio.wait_for(guide._wait_while_visitor_speaks(ctx, GuideState(crm=None)), 15)
    assert time.monotonic() - started < 15
