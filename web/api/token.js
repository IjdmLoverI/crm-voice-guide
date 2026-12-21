// POST /api/token?language=en, header X-Demo-Code -> a short-lived ticket to a room with one guide.
import { openVisit, Refused } from "../lib/rooms.js";

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") {
    res.setHeader("Allow", "POST");
    return res.status(405).json({ error: "Use POST." });
  }
  try {
    const choice = { language: req.query?.language, code: req.headers["x-demo-code"] };
    return res.status(200).json(await openVisit(process.env, choice));
  } catch (error) {
    if (error instanceof Refused) return res.status(error.status).json({ error: error.message });
    console.error("token request failed", error);
    return res.status(500).json({ error: "The demo could not start. Please try again in a minute." });
  }
}
