import { createHash, randomUUID, timingSafeEqual } from "node:crypto";
import { AccessToken, RoomAgentDispatch, RoomServiceClient } from "livekit-server-sdk";

export const VISIT_PREFIX = "crm-guide-";
export const MARK_PREFIX = "crm-count-";
export const AGENT_NAME = "crm-guide";
const LANGUAGES = ["en", "de", "fr", "uk"];
const DAY = 24 * 60 * 60;

/** The visitor cannot come in. `status` is the HTTP code and the message is shown on the page. */
export class Refused extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

/**
 * Opens one new room with the guide in it and returns { url, token } for the visitor.
 *
 * The room and the guide are created here, not by the token. A token that could call the guide
 * would work again after the visit ended, around every limit below.
 */
export async function openVisit(env, { language, code } = {}, roomService) {
  const { LIVEKIT_URL: url, LIVEKIT_API_KEY: key, LIVEKIT_API_SECRET: secret, DEMO_CODE: demoCode } = env;
  if (!url || !key || !secret) throw new Error("LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET must be set");
  if (demoCode && !sameText(code, demoCode)) {
    throw new Refused(403, "This demo opens only from the full link its author shared.");
  }

  const service = roomService ?? new RoomServiceClient(url.replace(/^ws/, "http"), key, secret);
  // LiveKit's full list lags a few seconds behind, so this first check is only a courtesy to
  // visitors. The limit for the day below is exact.
  const active = (await service.listRooms()).filter((room) => room.name.startsWith(VISIT_PREFIX));
  if (active.length >= Number(env.MAX_VISITORS ?? 3)) {
    throw new Refused(503, "All guides are busy right now. Please try again in a few minutes.");
  }
  await takePlaceForToday(service, Number(env.MAX_VISITS_PER_DAY ?? 15));

  const room = VISIT_PREFIX + randomUUID();
  await service.createRoom({
    name: room,
    emptyTimeout: 60,
    departureTimeout: 10,
    maxParticipants: 2,
    agents: [
      new RoomAgentDispatch({
        agentName: AGENT_NAME,
        metadata: JSON.stringify({ language: LANGUAGES.includes(language) ? language : "en" }),
      }),
    ],
  });

  const token = new AccessToken(key, secret, { identity: `visitor-${randomUUID()}`, ttl: "2m" });
  token.addGrant({ room, roomJoin: true, canPublish: true, canSubscribe: true, canPublishData: true });
  return { url, token: await token.toJwt() };
}

/**
 * Counts the visits of a day without a database: every day has numbered places, and a place is an
 * empty LiveKit room that removes itself a day later. Creating a room that exists returns the
 * existing one, so of two visitors who reach for the same place only one finds their own claim.
 */
async function takePlaceForToday(service, limit) {
  const today = new Date().toISOString().slice(0, 10);
  const places = Array.from({ length: limit }, (_, n) => `${MARK_PREFIX}${today}-${n + 1}`);
  const taken = new Set(limit > 0 ? (await service.listRooms(places)).map((room) => room.name) : []);
  const claim = randomUUID();
  for (const name of places.filter((place) => !taken.has(place))) {
    const place = await service.createRoom({ name, metadata: claim, emptyTimeout: DAY, maxParticipants: 1 });
    if (place.metadata === claim) return;
  }
  throw new Refused(429, "The demo has reached its limit for today. Please come back tomorrow.");
}

function sameText(given, expected) {
  const digest = (text) => createHash("sha256").update(String(text ?? "")).digest();
  return timingSafeEqual(digest(given), digest(expected));
}
