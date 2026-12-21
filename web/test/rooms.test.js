import assert from "node:assert/strict";
import test from "node:test";
import { TokenVerifier } from "livekit-server-sdk";
import { AGENT_NAME, ROOM_PREFIX, createRoom } from "../lib/rooms.js";

const env = { LIVEKIT_URL: "wss://example.test", LIVEKIT_API_KEY: "devkey", LIVEKIT_API_SECRET: "a-secret-that-is-long-enough-for-hs256" };
const withRooms = (names) => ({ listRooms: async () => names.map((name) => ({ name })) });

test("a ticket opens one new room and calls the guide into it", async () => {
  const { url, token } = await createRoom(env, withRooms([]));
  assert.equal(url, env.LIVEKIT_URL);
  const claims = await new TokenVerifier(env.LIVEKIT_API_KEY, env.LIVEKIT_API_SECRET).verify(token);
  assert.ok(claims.video.room.startsWith(ROOM_PREFIX));
  assert.equal(claims.video.roomJoin, true);
  assert.equal(claims.video.roomAdmin, undefined);
  assert.equal(claims.roomConfig.agents[0].agentName, AGENT_NAME);
  assert.equal(claims.roomConfig.maxParticipants, 2);
});

test("two visitors never share a room", async () => {
  const verifier = new TokenVerifier(env.LIVEKIT_API_KEY, env.LIVEKIT_API_SECRET);
  const rooms = await Promise.all([1, 2].map(async () => (await verifier.verify((await createRoom(env, withRooms([]))).token)).video.room));
  assert.notEqual(rooms[0], rooms[1]);
});

test("no ticket when every seat is taken", async () => {
  const busy = withRooms([1, 2, 3].map((n) => ROOM_PREFIX + n));
  assert.equal(await createRoom(env, busy), null);
});

test("rooms of other projects do not take seats", async () => {
  assert.ok(await createRoom(env, withRooms(["other-1", "other-2", "other-3", "other-4"])));
});

test("missing keys fail loudly", async () => {
  await assert.rejects(createRoom({}, withRooms([])), /LIVEKIT_URL/);
});
