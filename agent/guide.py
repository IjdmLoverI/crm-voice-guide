"""The voice agent: tools that connect what the model decides to what the browser does."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar

from livekit.agents import Agent, RunContext, ToolError, function_tool
from pydantic import BaseModel, Field

from crm import FIELDS, Crm, CrmError, Duplicate, Interrupted, Rejected, Saved, Verification
from gate import ConfirmationGate, NotConfirmed
from languages import DEFAULT, Language
from prompt import INSTRUCTIONS

logger = logging.getLogger("crm-guide")
T = TypeVar("T")

FieldName = Literal[
    "first_name", "last_name", "email", "phone", "street", "city", "state", "postal_code",
    "country", "description",
]
SETTLE_SECONDS = 1.2
LONGEST_HOLD_SECONDS = 8.0


class FieldValue(BaseModel):
    field: FieldName
    value: str = Field(description="Exactly what to enter. An empty string clears the field.")


async def _ignore(_event: dict[str, Any]) -> None:
    return None


@dataclass
class GuideState:
    """One visitor's session."""

    crm: Crm
    notify: Callable[[dict[str, Any]], Awaitable[None]] = _ignore
    gate: ConfirmationGate = field(default_factory=ConfirmationGate)
    # The browser has one pointer: two tools must never use it at the same time.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    visitor_quiet_since: float = float("-inf")
    duplicate_asked_at_turn: int | None = None
    ending: bool = False


Context = RunContext[GuideState]


class CrmGuide(Agent):
    def __init__(self, language: Language = DEFAULT) -> None:
        super().__init__(
            # The ears and the voice are set up for this one language, so the guide cannot switch.
            instructions=f"{INSTRUCTIONS}\nThe visitor chose {language.name}. Always speak {language.name}. "
            "If they want another language, tell them to end this session and pick it on the start page."
        )

    @function_tool
    async def open_contacts(self, ctx: Context) -> str:
        """Go to the Contacts list, where every contact in the CRM lives."""

        async def work(crm: Crm, checkpoint: Any) -> str:
            if await crm.is_editing() and (values := await crm.read_form()):
                raise CrmError(
                    f"Not opened: the form on the screen holds {_show(values)}, and leaving would "
                    "lose it. Ask the visitor. If they agree to drop it, call discard_form first."
                )
            await crm.open_contacts(checkpoint)
            return "The Contacts list is on the screen."

        return await self._act(ctx, work)

    @function_tool
    async def open_contact_form(self, ctx: Context) -> str:
        """Open an empty Create Contact form. Goes to the Contacts list first if needed."""

        async def work(crm: Crm, checkpoint: Any) -> str:
            if await crm.is_editing():
                values = await crm.read_form()
                return f"A form is already open and holds {_show(values)}."
            await crm.open_new_contact(checkpoint)
            ctx.userdata.gate.reset()
            return "An empty Create Contact form is on the screen."

        return await self._act(ctx, work)

    @function_tool
    async def fill_fields(self, ctx: Context, fields: list[FieldValue]) -> str:
        """Type one or more values into the open contact form, or correct values already there.

        Args:
            fields: The fields to fill, in the order the visitor should see them filled.
        """
        entered: dict[str, str] = {}

        async def work(crm: Crm, checkpoint: Any) -> str:
            if await crm.is_asking_about_duplicate():
                # "No, change the name" is an answer to the warning too: back to the form behind it.
                await checkpoint()
                await crm.close_duplicate_warning()
                ctx.userdata.duplicate_asked_at_turn = None
            for item in fields:
                entered[item.field] = await crm.set_field(item.field, item.value, checkpoint)
            return f"Entered and checked on the page: {_show(entered)}."

        def interrupted() -> str:
            rest = [item.field for item in fields if item.field not in entered]
            return f"Entered: {_show(entered)}. Not entered: {', '.join(rest)}."

        return await self._act(ctx, work, interrupted)

    @function_tool
    async def read_back_form(self, ctx: Context) -> str:
        """Read what the open form holds right now. Needed before every save."""

        async def work(crm: Crm, checkpoint: Any) -> str:
            values = await crm.read_form()
            # After an interruption the values will not be spoken, so they do not count as heard.
            await checkpoint()
            ctx.userdata.gate.reviewed(values)
            missing = "" if "last_name" in values else " The required last name is missing."
            return f"The form holds {_show(values)}.{missing} Say these values and ask whether to save."

        return await self._act(ctx, work)

    @function_tool
    async def save_contact(self, ctx: Context) -> str:
        """Press Save, then reload the record and check it. Only after the visitor agreed."""

        async def work(crm: Crm, checkpoint: Any) -> str:
            if await crm.is_asking_about_duplicate():
                raise CrmError(
                    "Not saved. The duplicate warning is still open: call answer_duplicate_warning."
                )
            values = await crm.read_form()
            ctx.userdata.gate.check(values)
            outcome = await crm.save(checkpoint)
            return await self._report_save(ctx, outcome, values)

        return await self._act(ctx, work, lambda: "Save was not pressed. Nothing was saved.")

    @function_tool
    async def answer_duplicate_warning(self, ctx: Context, create_anyway: bool) -> str:
        """Answer the CRM's warning that a similar contact already exists, as the visitor decided.

        Args:
            create_anyway: True to save a second contact, False to go back to the filled-in form.
        """

        async def work(crm: Crm, _checkpoint: Any) -> str:
            state = ctx.userdata
            if state.duplicate_asked_at_turn is None:
                raise CrmError("The CRM is not showing a duplicate warning.")
            if state.gate.user_turns <= state.duplicate_asked_at_turn:
                raise NotConfirmed("Tell the visitor about the similar contact and wait for an answer.")
            if not create_anyway:
                await crm.dismiss_duplicate()
                state.duplicate_asked_at_turn = None
                state.gate.reset()
                return (
                    "No second contact was created. The form is still open with its values. If the "
                    "visitor wants to change something, do it now. If they are done, call discard_form."
                )
            values = await crm.read_form()
            state.duplicate_asked_at_turn = None
            return await self._report_save(ctx, await crm.confirm_duplicate(), values)

        return await self._act(ctx, work)

    @function_tool
    async def edit_saved_contact(self, ctx: Context) -> str:
        """Open the contact that is on the screen for editing, to correct it after saving."""

        async def work(crm: Crm, checkpoint: Any) -> str:
            await crm.edit_record(checkpoint)
            ctx.userdata.gate.reset()
            return f"The saved contact is open for editing and holds {_show(await crm.read_form())}."

        return await self._act(ctx, work)

    @function_tool
    async def discard_form(self, ctx: Context) -> str:
        """Close the open form without saving what was typed."""

        async def work(crm: Crm, checkpoint: Any) -> str:
            await crm.discard(checkpoint)
            ctx.userdata.gate.reset()
            return "The form was closed and the typed values were not saved."

        return await self._act(ctx, work)

    # --- shared by all tools -------------------------------------------------------------------

    async def _report_save(
        self, ctx: Context, outcome: Saved | Rejected | Duplicate, values: dict[str, str]
    ) -> str:
        state = ctx.userdata
        if isinstance(outcome, Rejected):
            return f"NOT SAVED. The CRM refused the form: {'; '.join(outcome.problems)}."
        if isinstance(outcome, Duplicate):
            state.duplicate_asked_at_turn = state.gate.user_turns
            return (
                f"NOT SAVED YET. The CRM found a similar contact: {'; '.join(outcome.matches)}. "
                "Ask whether to create this one anyway, then call answer_duplicate_warning."
            )
        state.gate.reset()
        check: Verification = await state.crm.verify(values)
        await state.notify({"type": "saved", "url": check.url})
        if check.ok:
            return f"SAVED. The record was reloaded from the server and holds {_show(check.confirmed)}."
        return (
            "SAVED, BUT NOT AS ENTERED. After reloading, these fields hold something else: "
            f"{_show(check.wrong)}. Tell the visitor and offer to correct it."
        )

    async def _act(
        self,
        ctx: Context,
        work: Callable[[Crm, Callable[[], Awaitable[None]]], Awaitable[str]],
        on_interrupt: Callable[[], str] = lambda: "The step was not completed.",
    ) -> str:
        """Run one browser step and always answer with what really happened."""
        state = ctx.userdata

        async def checkpoint() -> None:
            await _wait_while_visitor_speaks(ctx, state)
            if ctx.speech_handle.interrupted:
                raise Interrupted

        started = time.monotonic()
        try:
            async with state.lock:
                result = await work(state.crm, checkpoint)
        except Interrupted:
            result = f"INTERRUPTED by the visitor. {on_interrupt()}"
        except (CrmError, NotConfirmed) as error:
            raise ToolError(str(error)) from error
        except Exception as error:
            logger.exception("%s failed", ctx.function_call.name)
            raise ToolError(
                "The browser step failed for a technical reason and it is unknown how far it got. "
                "Do not say it succeeded. Apologise, and offer to check the screen or start again."
            ) from error
        # Only the kind of result: what the visitor said does not belong in the logs.
        kind = "stopped by the visitor" if result.startswith("INTERRUPTED") else "finished"
        logger.info("%s %s after %.1fs", ctx.function_call.name, kind, time.monotonic() - started)
        return result


async def _wait_while_visitor_speaks(ctx: Context, state: GuideState) -> None:
    """Hold the hands still while the visitor talks.

    Speech counts as an interruption only once it is recognised as words. Until then the visitor
    would watch the guide type on over their "wait!", so typing pauses at the first sound and
    continues shortly after if it was only a cough. A noisy room can look like endless speech, so
    the hold has a limit.
    """
    give_up_at = time.monotonic() + LONGEST_HOLD_SECONDS
    while time.monotonic() < give_up_at and not ctx.speech_handle.interrupted and (
        ctx.session.user_state == "speaking"
        or time.monotonic() - state.visitor_quiet_since < SETTLE_SECONDS
    ):
        await asyncio.sleep(0.05)


def _show(values: dict[str, str]) -> str:
    if not values:
        return "no values"
    return json.dumps({FIELDS[name].label: value for name, value in values.items()}, ensure_ascii=False)
