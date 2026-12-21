import { randomUUID } from "node:crypto";
import { AccessToken, RoomAgentDispatch, RoomConfiguration, RoomServiceClient } from "livekit-server-sdk";

export const ROOM_PREFIX = "crm-guide-";
export const AGENT_NAME = "crm-guide";
const LANGUAGES = ["en", "de", "fr", "uk"];

/** Returns { url, token }, or null when the maximum number of visitors is already inside. */
export async function createRoom(env, language, roomService) {
  const { LIVEKIT_URL: url, LIVEKIT_API_KEY: key, LIVEKIT_API_SECRET: secret } = env;
  if (!url || !key || !secret) throw new Error("LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET must be set");

  const service = roomService ?? new RoomServiceClient(url.replace(/^ws/, "http"), key, secret);
  const limit = Number(env.MAX_VISITORS ?? 3);
  const active = (await service.listRooms()).filter((room) => room.name.startsWith(ROOM_PREFIX));
  if (active.length >= limit) return null;

  const room = ROOM_PREFIX + randomUUID();
  const token = new AccessToken(key, secret, { identity: `visitor-${randomUUID()}`, ttl: "10m" });
  token.addGrant({ room, roomJoin: true, canPublish: true, canSubscribe: true, canPublishData: true });
  token.roomConfig = new RoomConfiguration({
    emptyTimeout: 30,
    departureTimeout: 10,
    maxParticipants: 2,
    agents: [new RoomAgentDispatch({
      agentName: AGENT_NAME,
      metadata: JSON.stringify({ language: LANGUAGES.includes(language) ? language : "en" }),
    })],
  });
  return { url, token: await token.toJwt() };
}
