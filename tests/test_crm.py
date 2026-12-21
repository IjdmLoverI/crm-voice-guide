"""The browser layer against a real EspoCRM running next to the tests (see dev/compose.yml)."""

import asyncio

import pytest

from crm import CrmError, Duplicate, Interrupted, Rejected, Saved


def stop_after(calls: int):
    """A checkpoint that behaves as if the visitor spoke at the given moment."""
    count = 0

    async def checkpoint():
        nonlocal count
        count += 1
        if count > calls:
            raise Interrupted

    return checkpoint


async def fill(crm, **values):
    await crm.open_new_contact()
    for name, value in values.items():
        await crm.set_field(name, value)


async def test_every_field_survives_a_reload(crm, surname):
    values = {
        "first_name": "Maya",
        "last_name": surname,
        "email": f"{surname.lower()}@example.com",
        "phone": "+44 20 7946 0018",
        "street": "12 Harbour Road",
        "city": "Bristol",
        "state": "Avon",
        "postal_code": "BS1 4XE",
        "country": "United Kingdom",
        "description": "Met at the harbour fair.\nPrefers a call before noon.",
    }
    await fill(crm, **values)
    form = await crm.read_form()
    assert set(form) == set(values)
    assert isinstance(await crm.save(), Saved)
    check = await crm.verify(form)
    assert check.wrong == {}
    assert set(check.confirmed) == set(values)


@pytest.mark.parametrize(
    ("spoken", "shown"),
    [
        ("+44 20 7946 0018", "442079460018"),
        ("+380 44 123 4567", "380441234567"),
        ("415-555-0132", "14155550132"),
    ],
)
async def test_phone_numbers_are_not_swallowed(crm, surname, spoken, shown):
    await fill(crm, last_name=surname, phone=spoken)
    form = await crm.read_form()
    assert "".join(c for c in form["phone"] if c.isdigit()) == shown
    assert isinstance(await crm.save(), Saved)
    assert (await crm.verify(form)).ok


async def test_a_value_the_field_refuses_is_reported(crm):
    await crm.open_new_contact()
    with pytest.raises(CrmError, match="did not accept"):
        await crm.set_field("phone", "call me maybe")


async def test_interrupted_typing_restores_the_field(crm):
    await crm.open_new_contact()
    await crm.set_field("first_name", "Maya")
    with pytest.raises(Interrupted):
        await crm.set_field("first_name", "Alexandria", stop_after(4))
    assert await crm.read_field("first_name") == "Maya"


async def test_saving_works_with_the_public_demos_address(crm, surname):
    """The public demo keeps "?l=en_US" in the address after signing in."""
    await crm.page.goto(crm.base_url + "/?l=en_US#Contact")
    await fill(crm, last_name=surname)
    form = await crm.read_form()
    outcome = await crm.save()
    assert isinstance(outcome, Saved) and "?l=en_US#Contact/view/" in outcome.url
    assert (await crm.verify(form)).ok


async def test_correction_before_saving(crm, surname):
    await fill(crm, first_name="Maya", last_name=surname)
    await crm.set_field("first_name", "Mia")
    form = await crm.read_form()
    assert isinstance(await crm.save(), Saved)
    check = await crm.verify(form)
    assert check.ok and check.confirmed["first_name"] == "Mia"


async def test_correction_after_saving_changes_the_same_record(crm, surname):
    await fill(crm, first_name="Maya", last_name=surname)
    first = await crm.save()
    await crm.edit_record()
    await crm.set_field("first_name", "Mia")
    form = await crm.read_form()
    second = await crm.save()
    assert isinstance(second, Saved) and second.url == first.url
    assert (await crm.verify(form)).ok


async def test_a_slow_server_does_not_lose_a_correction(crm, surname):
    """The page leaves edit mode at once; the change must still reach the server."""

    async def slow(route):
        if route.request.method == "PUT":
            await asyncio.sleep(1.5)
        await route.continue_()

    await fill(crm, first_name="Maya", last_name=surname)
    await crm.save()
    await crm.page.route("**/api/v1/Contact/*", slow)
    await crm.edit_record()
    await crm.set_field("first_name", "Mia")
    form = await crm.read_form()
    assert isinstance(await crm.save(), Saved)
    assert (await crm.verify(form)).wrong == {}


async def test_a_lost_connection_is_not_called_saved(crm, surname):
    await fill(crm, first_name="Maya", last_name=surname)
    await crm.save()
    await crm.edit_record()
    await crm.set_field("first_name", "Mia")
    await crm.page.route("**/api/v1/Contact/*", lambda route: route.abort())
    try:
        outcome = await crm.save()
    except CrmError as error:
        assert "unknown whether it was saved" in str(error)
    else:
        assert not isinstance(outcome, Saved)


async def test_an_interruption_before_the_click_saves_nothing(crm, surname):
    await fill(crm, last_name=surname)
    with pytest.raises(Interrupted):
        await crm.save(stop_after(1))
    assert await crm.is_editing()
    assert crm.page.url.endswith("#Contact/create")


async def test_missing_last_name_is_rejected_then_fixed(crm, surname):
    await fill(crm, first_name="Maya")
    outcome = await crm.save()
    assert isinstance(outcome, Rejected) and "Last Name" in outcome.problems[0]
    await crm.set_field("last_name", surname)
    assert isinstance(await crm.save(), Saved)


async def test_only_new_errors_are_reported(crm, surname):
    await fill(crm, first_name="Maya", email="maya at example")
    first = await crm.save()
    assert isinstance(first, Rejected) and len(first.problems) == 2
    await crm.set_field("last_name", surname)
    second = await crm.save()
    assert isinstance(second, Rejected)
    assert len(second.problems) == 1 and "mail" in second.problems[0]


async def test_duplicate_can_be_cancelled_or_confirmed(crm, surname):
    await fill(crm, first_name="Maya", last_name=surname)
    assert isinstance(await crm.save(), Saved)

    await fill(crm, first_name="Maya", last_name=surname)
    outcome = await crm.save()
    assert isinstance(outcome, Duplicate) and any(surname in match for match in outcome.matches)
    await crm.discard()
    assert not await crm.is_editing()

    await fill(crm, first_name="Maya", last_name=surname)
    assert isinstance(await crm.save(), Duplicate)
    assert isinstance(await crm.confirm_duplicate(), Saved)


async def test_verification_notices_a_wrong_value(crm, surname):
    await fill(crm, first_name="Maya", last_name=surname, city="Lisbon")
    form = await crm.read_form()
    assert isinstance(await crm.save(), Saved)
    check = await crm.verify({**form, "city": "Porto", "email": "never@example.com"})
    assert set(check.wrong) == {"city", "email"}


async def test_tools_refuse_to_work_without_a_form(crm):
    with pytest.raises(CrmError):
        await crm.set_field("first_name", "Maya")
    with pytest.raises(CrmError):
        await crm.save()
    with pytest.raises(CrmError):
        await crm.edit_record()
