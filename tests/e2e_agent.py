"""The real worker with a scripted model and no speech services, for the end-to-end test."""

import uuid

import main
from livekit.agents import AgentSession, cli
from scripted import ScriptedLLM, SilentTTS, call, say



def build_session(state, language):
    surname = "E2e" + uuid.uuid4().hex[:8]
    model = ScriptedLLM(
        call("open_contact_form", "Let me open the contact form."),
        call("fill_fields", "I am typing the name and the city.", fields=[
            {"field": "first_name", "value": "Maya"},
            {"field": "last_name", "value": surname},
            {"field": "phone", "value": "+44 20 7946 0018"},
            {"field": "city", "value": "Bristol"},
        ]),
        call("read_back_form"),
        say("The form says Maya, from Bristol. Shall I save it?"),
        call("save_contact", "Saving now."),
        say("The contact is saved and checked."),
    )
    return AgentSession(llm=model, tts=SilentTTS(), vad=None, userdata=state, max_tool_steps=8)


main.build_session = build_session

if __name__ == "__main__":
    main.warm_up()
    cli.run_app(main.server)
