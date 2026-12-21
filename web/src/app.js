import { Room, RoomEvent, Track, createLocalAudioTrack } from "livekit-client";

const $ = (id) => document.getElementById(id);
const LABELS = {
  connecting: "Connecting…",
  initializing: "Opening EspoCRM…",
  listening: "Listening",
  thinking: "Working…",
  speaking: "Speaking",
  idle: "Not started",
  ended: "Ended",
  waking: "Waking up the guide. This can take 20 seconds…",
};
const WAKING_AFTER = 6_000;
const GIVE_UP_AFTER = 45_000;

let room = null;
let deadline = null;
let clock = null;
let waiting = [];
let lines = new Map();

$("start-voice").addEventListener("click", () => start(true));
$("start-text").addEventListener("click", () => start(false));
$("end").addEventListener("click", () => room?.disconnect());
$("mute").addEventListener("click", toggleMute);
$("composer").addEventListener("submit", sendText);

async function start(withMicrophone) {
  setBusy(true);
  showError("");
  setStatus("connecting");
  $("log").replaceChildren();
  $("record").hidden = true;
  lines = new Map();

  const next = new Room({ adaptiveStream: false, dynacast: false });
  let microphone = null;
  try {
    // Ask for the microphone first: a refusal should not take a seat.
    if (withMicrophone) {
      microphone = await createLocalAudioTrack({ echoCancellation: true, noiseSuppression: true, autoGainControl: true })
        .catch(explainMicrophone);
    }
    const response = await fetch(`/api/token?language=${$("language").value}`, {
      method: "POST",
      headers: { "X-Demo-Code": new URLSearchParams(location.search).get("code") ?? "" },
    });
    const ticket = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(ticket.error ?? "The demo could not start. Please try again.");

    listen(next);
    await next.connect(ticket.url, ticket.token);
    if (microphone) await next.localParticipant.publishTrack(microphone, { source: Track.Source.Microphone });
    await next.startAudio().catch(() => {});
    room = next;
    setLive(true, withMicrophone);
    if ($("view").hidden) waitForGuide(next);
  } catch (error) {
    microphone?.stop();
    await next.disconnect().catch(() => {});
    showError(error.message);
    setStatus("idle");
  } finally {
    setBusy(false);
  }
}

/** A guide that has been asleep needs a moment, and one that never comes must not leave a dead page. */
function waitForGuide(target) {
  setStatus("initializing");
  waiting = [
    setTimeout(() => setStatus("waking"), WAKING_AFTER),
    setTimeout(async () => {
      await target.disconnect();
      showError("The guide did not answer. Please try again in a minute.");
    }, GIVE_UP_AFTER),
  ];
}

function stopWaiting() {
  waiting.forEach(clearTimeout);
  waiting = [];
}

function explainMicrophone(error) {
  if (error.name === "NotAllowedError") {
    throw new Error("The browser blocked the microphone. Allow it and try again, or start without it and type.");
  }
  throw new Error("No working microphone was found. Start without it and type instead.");
}

function listen(target) {
  target.on(RoomEvent.TrackSubscribed, (track) => {
    if (track.kind === Track.Kind.Video) {
      stopWaiting();
      track.attach($("view"));
      $("view").hidden = false;
      $("intro").hidden = true;
    } else {
      $("audio").append(track.attach());
    }
  });
  target.on(RoomEvent.TrackUnsubscribed, (track) => track.detach().forEach((el) => el.id !== "view" && el.remove()));
  target.on(RoomEvent.ParticipantAttributesChanged, (_changed, participant) => {
    const state = participant.attributes["lk.agent.state"];
    if (state && participant !== target.localParticipant) setStatus(state);
  });
  target.on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
    if (topic === "guide") onGuideEvent(JSON.parse(new TextDecoder().decode(payload)));
  });
  target.on(RoomEvent.Disconnected, () => finish(target));

  target.registerTextStreamHandler("lk.transcription", async (reader, sender) => {
    const { attributes = {}, id } = reader.info;
    const key = attributes["lk.segment_id"] ?? id;
    const mine = sender.identity === target.localParticipant.identity;
    let text = "";
    for await (const chunk of reader) {
      text += chunk;
      say(key, mine, text);
    }
  });
}

function onGuideEvent(event) {
  if (event.type === "saved") {
    $("record").href = event.url;
    $("record").hidden = false;
  } else if (event.type === "started") {
    deadline = Date.now() + event.seconds * 1000;
    clock ??= setInterval(tick, 1000);
    tick();
  } else if (event.type === "error") {
    note(event.message);
  }
}

function tick() {
  const left = Math.max(0, Math.round((deadline - Date.now()) / 1000));
  $("time").textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left`;
}

function say(key, mine, text) {
  if (!text.trim()) return;
  let item = lines.get(key);
  if (!item) {
    item = document.createElement("li");
    item.className = mine ? "you" : "guide";
    lines.set(key, item);
    $("log").append(item);
  }
  item.textContent = text.trim();
  $("log").scrollTop = $("log").scrollHeight;
}

function note(text) {
  const item = document.createElement("li");
  item.className = "note";
  item.textContent = text;
  $("log").append(item);
}

async function sendText(event) {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text || !room) return;
  $("text").value = "";
  say(crypto.randomUUID(), true, text);
  try {
    await room.localParticipant.sendText(text, { topic: "lk.chat" });
  } catch {
    note("That message was not delivered. Please send it again.");
  }
}

async function toggleMute() {
  const enabled = room.localParticipant.isMicrophoneEnabled;
  await room.localParticipant.setMicrophoneEnabled(!enabled);
  $("mute").textContent = enabled ? "Unmute" : "Mute";
  $("mute").setAttribute("aria-pressed", String(enabled));
}

function finish(target) {
  if (room !== target) return;
  stopWaiting();
  room = null;
  clearInterval(clock);
  clock = null;
  setLive(false, false);
  setStatus("ended");
  $("view").hidden = true;
  $("intro").hidden = false;
  $("audio").replaceChildren();
  $("time").textContent = "";
  note("The session has ended. Start again whenever you like.");
}

function setLive(live, withMicrophone) {
  for (const id of ["text", "send", "end"]) $(id).disabled = !live;
  $("mute").disabled = !(live && withMicrophone);
  $("mute").textContent = "Mute";
  $("mute").setAttribute("aria-pressed", "false");
  // On a phone, focusing the field would cover the live view with the keyboard.
  if (live && !withMicrophone && matchMedia("(pointer: fine)").matches) $("text").focus();
}

function setBusy(busy) {
  for (const id of ["start-voice", "start-text", "language"]) $(id).disabled = busy;
}

function setStatus(state) {
  $("status").dataset.state = state;
  $("status").textContent = LABELS[state] ?? state;
}

function showError(message) {
  $("error").textContent = message;
  $("error").hidden = !message;
}
