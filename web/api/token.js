// POST /api/token -> a short-lived ticket to a fresh room with one guide in it.
import { createRoom } from "../lib/rooms.js";

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") {
    res.setHeader("Allow", "POST");
    return res.status(405).json({ error: "Use POST." });
  }
  try {
    const ticket = await createRoom(process.env, req.query?.language);
    if (!ticket) {
      return res.status(503).json({ error: "All guides are busy right now. Please try again in a few minutes." });
    }
    return res.status(200).json(ticket);
  } catch (error) {
    console.error("token request failed", error);
    return res.status(500).json({ error: "The demo could not start. Please try again in a minute." });
  }
}
