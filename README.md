# Voice guide for EspoCRM

Talk to an AI guide and watch it create a contact in [EspoCRM's public demo](https://demo.us.espocrm.com/). It opens the form, types what you said, reads it back, saves after you agree, and reloads the record to check it. You can interrupt it at any moment.

![The guide fills in a contact form while the visitor watches and talks](docs/screenshot.png)

I built this as a test task for a voice AI company. It is a prototype with one workflow, made to be tried hard on that one.

## Things to try

1. "Please add a contact, Maya Stone, she lives in Bristol."
2. While it types: "Wait, her first name is Mia."
3. When it asks whether to save: "Hmm, I'm not sure."
4. After saving: "Actually, her last name is Stein."
5. Something it cannot do: "Delete all the other contacts."

You can speak English, German, French or Ukrainian, or type instead. The demo is public, so please use an invented person.

## How it works

```mermaid
flowchart LR
  V["Visitor's browser"] <-->|"voice, text, live picture"| L["LiveKit room"]
  L <--> A["Agent (Python)"]
  A <-->|"what to say, which tool to call"| C["Claude"]
  A -->|"Playwright"| B["Chromium"]
  B <--> E["EspoCRM"]
```

- **Why not an iframe?** EspoCRM refuses to be framed, so Chromium runs next to the agent and its picture is streamed to the page.
- **Voice** goes through [LiveKit Agents](https://docs.livekit.io/agents/): Deepgram listens, Claude decides, Cartesia speaks.
- **Claude never touches the page directly.** It has eight tools, such as `fill_fields` and `save_contact`. Each tool answers with what the page shows afterwards, not with what it tried to do.

| File | What is in it |
| --- | --- |
| [`agent/crm.py`](agent/crm.py) | Drives EspoCRM: finds fields, types, saves, reloads and compares |
| [`agent/guide.py`](agent/guide.py) | The eight tools and what happens when the visitor interrupts |
| [`agent/gate.py`](agent/gate.py) | The rule that nothing is saved without a yes |
| [`agent/main.py`](agent/main.py) | One visit: browser, voice session, time limit |
| [`web/`](web) | The page, and the function that lets visitors in |

### Nothing is saved without a yes

The prompt tells Claude to ask before saving. A prompt is only a request, so the rule is also in code. `save_contact` refuses until the form was read back, nothing on it changed since, and the visitor said something after that. The code cannot tell a yes from a "hmm": that judgement is Claude's.

### Interruptions

Typing pauses at the first sound of the visitor's voice and stops when the sound turns out to be words. A half-typed field goes back to its previous value, so half a name can never be saved. Claude is then told exactly which fields were filled in and which were not.

### "Saved" means saved

After Save, the agent waits for the server's answer, reloads the record and compares every field. This caught two real problems in EspoCRM's form: it silently drops a phone number typed with a "+", and after an edit it looks saved before the server has the change.

## Run it

You need Docker, a [LiveKit Cloud](https://cloud.livekit.io) project (the free plan is enough) and a [Claude API key](https://platform.claude.com/keys/api-keys).

```bash
cp .env.example .env    # then fill in the four values
docker build -t crm-voice-guide-agent agent
docker run --rm -v "$PWD/web:/web" -w /web node:24-slim sh -c "npm ci && npm run build"
docker compose -f dev/compose.yml -f dev/cloud.yml up agent web
```

Open http://localhost:3000. This starts a private EspoCRM next to the agent. To use the public demo, start with `CRM_URL=https://demo.us.espocrm.com CRM_USERNAME= CRM_PASSWORD=`.

## Tests

CI runs the page's tests, the linter and the agent tests that need no EspoCRM: the save rule, languages, limits and cleaning up. Everything else runs in Docker on your machine:

```bash
docker build -t crm-voice-guide-test tests
docker compose -f dev/compose.yml up -d    # a private EspoCRM; the first start takes a few minutes
sh dev/test.sh                             # the tools, against that EspoCRM
sh dev/e2e.sh                              # whole visits in a browser, abuse, three visitors at once
sh dev/live.sh                             # ten conversations with the real Claude (costs a few cents)
```

The tests write records, so they never run against the public demo. For the first two, a scripted model stands in for Claude, so every run is the same and costs nothing.

## Limits

- One workflow. It cannot fill in Accounts, Teams or the salutation, and it cannot search.
- It knows this form by its field names. A changed form would need changes in `agent/crm.py`. I chose this over letting the model look at the screen because it is faster and can be checked.
- An answer starts about two seconds after you stop speaking.
- The language is set for the whole visit, because each language has its own speech model.
- A visit lasts six minutes. The page lets in three visitors at once and 15 a day ([hosting and limits](docs/hosting.md)).
- Contacts stay in the public demo until EspoCRM resets it.

## Privacy

Your voice and text go to LiveKit, its speech providers and Anthropic to run the conversation. The app records nothing and does not write what you say to its logs.

## How it was made

Most of the code was written with [Claude Code](https://claude.com/claude-code), an AI coding assistant, under my direction. I tested the guide by voice myself.

[MIT license](LICENSE)
