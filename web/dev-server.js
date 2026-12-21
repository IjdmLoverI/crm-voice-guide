// Serves public/ and api/token locally the way Vercel does. For development only.
import { createReadStream, existsSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import token from "./api/token.js";

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css" };
const root = join(import.meta.dirname, "public");
const port = Number(process.env.PORT ?? 3000);

createServer((req, res) => {
  const { pathname: path, searchParams } = new URL(req.url, "http://localhost");
  if (path === "/api/token") {
    req.query = Object.fromEntries(searchParams);
    res.status = (code) => ((res.statusCode = code), res);
    res.json = (body) => (res.setHeader("Content-Type", "application/json"), res.end(JSON.stringify(body)));
    return token(req, res);
  }
  const file = join(root, normalize(path === "/" ? "/index.html" : path));
  if (!file.startsWith(root) || !existsSync(file)) return res.writeHead(404).end("Not found");
  res.writeHead(200, { "Content-Type": TYPES[extname(file)] ?? "application/octet-stream" });
  createReadStream(file).pipe(res);
}).listen(port, () => console.log(`http://localhost:${port}`));
