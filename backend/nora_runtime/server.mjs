// Tiny loopback-only inference service for the demo; no conversations are persisted.
import { createServer } from "node:http";
import { getLlama, LlamaChatSession } from "node-llama-cpp";

const [modelPath, portValue = "11445"] = process.argv.slice(2);
const port = Number(portValue);
if (!modelPath || !Number.isInteger(port) || port < 1024 || port > 65535) {
  throw new Error("Uso: node server.mjs <modelo.gguf> [puerto]");
}
const llama = await getLlama({ gpu: false, logLevel: "error" });
const model = await llama.loadModel({ modelPath, gpuLayers: 0 });
const context = await model.createContext({ contextSize: 2048 });
let running = false;

function send(res, status, json) {
  if (res.destroyed) return;
  res.writeHead(status, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
  res.end(JSON.stringify(json));
}
const server = createServer(async (req, res) => {
  if (req.method === "GET" && req.url === "/health") return send(res, 200, { ready: true });
  if (req.method !== "POST" || req.url !== "/api/chat") return send(res, 404, { error: "Ruta no disponible" });
  if (running) return send(res, 429, { error: "Nora está ocupada" });
  running = true;
  let sequence;
  try {
    const chunks = [];
    let length = 0;
    for await (const chunk of req) {
      length += chunk.length;
      if (length > 16000) return send(res, 413, { error: "Pregunta demasiado larga" });
      chunks.push(chunk);
    }
    const body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    const [system, question] = body.messages ?? [];
    if (body.stream !== false || system?.role !== "system" || question?.role !== "user" ||
        typeof system.content !== "string" || typeof question.content !== "string") {
      return send(res, 422, { error: "Pregunta inválida" });
    }
    sequence = context.getSequence();
    const chat = new LlamaChatSession({ contextSequence: sequence, systemPrompt: system.content });
    const content = await chat.prompt(question.content, { temperature: 0.1, maxTokens: 150 });
    return send(res, 200, { message: { role: "assistant", content } });
  } catch {
    return send(res, 503, { error: "Modelo local no disponible para esta pregunta" });
  } finally {
    try { sequence?.dispose(); } finally { running = false; }
  }
});
server.requestTimeout = 30000;
server.listen(port, "127.0.0.1", () => console.log("Nora IA local lista."));
