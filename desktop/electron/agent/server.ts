import http from "node:http";
import { agentService } from "./agentService";

export type AgentServerOptions = {
  port: number;
  getApiKey: () => string | null;
  getWorkspaceRoot: () => string;
};

function writeSse(res: http.ServerResponse, event: string, data: unknown): void {
  res.write(`event: ${event}\n`);
  res.write(`data: ${JSON.stringify(data)}\n\n`);
}

function readBody(req: http.IncomingMessage): Promise<string> {
  return new Promise((resolve, reject) => {
    let body = "";
    req.on("data", (chunk) => {
      body += chunk;
    });
    req.on("end", () => resolve(body));
    req.on("error", reject);
  });
}

export function startAgentServer(options: AgentServerOptions): http.Server {
  const { port, getApiKey, getWorkspaceRoot } = options;

  function syncAgent(): boolean {
    const apiKey = getApiKey();
    if (!apiKey) {
      agentService.clear();
      return false;
    }
    agentService.configure({ apiKey, workspaceRoot: getWorkspaceRoot() });
    return true;
  }

  const server = http.createServer(async (req, res) => {
    res.setHeader("Access-Control-Allow-Origin", "*");
    res.setHeader("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
    res.setHeader("Access-Control-Allow-Headers", "Content-Type");

    if (req.method === "OPTIONS") {
      res.writeHead(204);
      res.end();
      return;
    }

    const url = req.url?.split("?")[0];

    if (req.method === "GET" && url === "/health") {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ status: "ok", mode: "desktop-js" }));
      return;
    }

    if (req.method === "GET" && url === "/v1/health/deepseek") {
      if (!syncAgent()) {
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ detail: "DEEPSEEK_API_KEY not set" }));
        return;
      }
      try {
        await agentService.probeDeepSeek();
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ status: "ok", provider: "deepseek" }));
      } catch (err) {
        const name = err instanceof Error ? err.constructor.name : "Error";
        res.writeHead(502, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ detail: `DeepSeek probe failed: ${name}` }));
      }
      return;
    }

    if (req.method === "POST" && url === "/v1/chat") {
      if (!syncAgent()) {
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ detail: "DEEPSEEK_API_KEY not set" }));
        return;
      }

      let payload: { flow_id?: string; thread_id?: string; message?: string };
      try {
        payload = JSON.parse(await readBody(req));
      } catch {
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ detail: "invalid JSON" }));
        return;
      }

      if (payload.flow_id !== "general-react") {
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ detail: `unknown flow_id: ${payload.flow_id}` }));
        return;
      }
      if (!payload.thread_id || !payload.message) {
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ detail: "thread_id and message required" }));
        return;
      }

      res.writeHead(200, {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        Connection: "keep-alive",
      });

      try {
        const events = agentService.streamEvents(payload.thread_id, payload.message);
        for await (const event of events) {
          if (event.event === "on_chat_model_stream") {
            const chunk = event.data?.chunk as { content?: string } | undefined;
            if (chunk?.content) {
              writeSse(res, "message", { content: chunk.content });
            }
          } else if (event.event === "on_tool_start") {
            writeSse(res, "tool_start", {
              call_id: event.run_id ?? "",
              name: event.name ?? "",
            });
          } else if (event.event === "on_tool_end") {
            writeSse(res, "tool_end", {
              call_id: event.run_id ?? "",
              name: event.name ?? "",
              ok: true,
            });
          }
        }
        writeSse(res, "done", {});
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        writeSse(res, "message", { content: `\n\nError: ${message}` });
        writeSse(res, "done", {});
      }
      res.end();
      return;
    }

    res.writeHead(404);
    res.end();
  });

  server.listen(port, "127.0.0.1");
  return server;
}
