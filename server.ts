import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import express from "express";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT) || 3000;
const HOST = "0.0.0.0";

const BACKEND_DIR = path.resolve(__dirname, "backend");
const DATA_DIR = path.resolve(__dirname, "data");
const DB_PATH = path.join(DATA_DIR, "libraries", "default", "library.db");

fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });

function toSnakeCase(key: string): string {
  return key.replace(/([A-Z])/g, "_$1").toLowerCase();
}

function snakeCaseKeys(obj: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(obj)) {
    if (value !== undefined) {
      out[toSnakeCase(key)] = value;
    }
  }
  return out;
}

function mapCommandAndArgs(
  command: string,
  rawArgs: Record<string, unknown> | undefined,
): { pyCommand: string; pyArgs: Record<string, unknown> } {
  const args = rawArgs ?? {};

  if (command === "search_library") {
    return { pyCommand: "search", pyArgs: snakeCaseKeys(args) };
  }
  if (command === "get_window_settings") {
    return { pyCommand: "all_settings", pyArgs: {} };
  }
  if (command === "set_window_setting") {
    return { pyCommand: "set_setting", pyArgs: snakeCaseKeys(args) };
  }
  if (command === "update_automation_rule") {
    const fields =
      args.fields && typeof args.fields === "object" && !Array.isArray(args.fields)
        ? snakeCaseKeys(args.fields as Record<string, unknown>)
        : {};
    return {
      pyCommand: "update_automation_rule",
      pyArgs: {
        ...fields,
        rule_id: args.ruleId ?? args.rule_id,
      },
    };
  }

  return { pyCommand: command, pyArgs: snakeCaseKeys(args) };
}

interface CliResponse {
  id?: number;
  ok: boolean;
  data?: unknown;
  error?: string;
  error_type?: string;
}

type PendingRequest = {
  resolve: (resp: CliResponse) => void;
  timer: ReturnType<typeof setTimeout>;
};

class PythonWorkerClient {
  private proc: ReturnType<typeof spawn> | null = null;
  private buffer = "";
  private nextId = 1;
  private pending = new Map<number, PendingRequest>();

  private ensureStarted() {
    if (this.proc && !this.proc.killed && this.proc.exitCode === null) {
      return this.proc;
    }

    const child = spawn("python3", ["-m", "dorwy.cli", "--worker"], {
      cwd: __dirname,
      env: {
        ...process.env,
        PYTHONPATH: BACKEND_DIR,
        PYTHONUNBUFFERED: "1",
      },
      stdio: ["pipe", "pipe", "pipe"],
    });

    this.proc = child;
    this.buffer = "";

    child.stdout?.on("data", (chunk: Buffer) => {
      this.buffer += chunk.toString("utf8");
      let newlineIdx = this.buffer.indexOf("\n");
      while (newlineIdx !== -1) {
        const line = this.buffer.slice(0, newlineIdx).trim();
        this.buffer = this.buffer.slice(newlineIdx + 1);
        newlineIdx = this.buffer.indexOf("\n");

        if (!line) continue;
        try {
          const parsed = JSON.parse(line) as CliResponse;
          if (typeof parsed.id === "number") {
            const entry = this.pending.get(parsed.id);
            if (entry) {
              clearTimeout(entry.timer);
              this.pending.delete(parsed.id);
              entry.resolve(parsed);
            }
          }
        } catch {
          // Ignore malformed line; timeouts handle stuck requests cleanly.
        }
      }
    });

    child.stderr?.on("data", (chunk: Buffer) => {
      const msg = chunk.toString("utf8").trim();
      if (msg) console.error("[dorwy-worker]", msg);
    });

    const failAll = (reason: string) => {
      if (this.proc === child) this.proc = null;
      for (const [id, entry] of this.pending.entries()) {
        clearTimeout(entry.timer);
        this.pending.delete(id);
        entry.resolve({ ok: false, error: reason, error_type: "WorkerExitError" });
      }
    };

    child.on("error", (err) => failAll(err.message));
    child.on("close", (code) => failAll(`Python worker exited with code ${code ?? "unknown"}`));

    return child;
  }

  invoke(command: string, args: Record<string, unknown>): Promise<CliResponse> {
    return new Promise((resolve) => {
      const child = this.ensureStarted();
      const id = this.nextId++;
      const timer = setTimeout(() => {
        this.pending.delete(id);
        resolve({ ok: false, error: `Command ${command} timed out`, error_type: "TimeoutError" });
      }, 60_000);

      this.pending.set(id, { resolve, timer });
      try {
        child.stdin?.write(`${JSON.stringify({ id, command, args, db_path: DB_PATH })}\n`);
      } catch (err) {
        clearTimeout(timer);
        this.pending.delete(id);
        resolve({
          ok: false,
          error: err instanceof Error ? err.message : String(err),
          error_type: "WriteError",
        });
      }
    });
  }
}

const worker = new PythonWorkerClient();

function runPythonCli(command: string, args: Record<string, unknown>): Promise<CliResponse> {
  return worker.invoke(command, args);
}

const ALLOWED_IMAGE_EXTS = new Set([
  ".jpg",
  ".jpeg",
  ".png",
  ".webp",
  ".gif",
  ".bmp",
  ".svg",
]);

async function startServer() {
  // Initialize SQLite library schema once on boot so concurrent client startup requests don't race.
  await runPythonCli("init_library", {});

  const app = express();
  app.use(express.json({ limit: "10mb" }));

  app.post("/api/invoke", async (req, res) => {
    const { command, args } = (req.body ?? {}) as {
      command?: string;
      args?: Record<string, unknown>;
    };
    if (!command || typeof command !== "string") {
      res.status(400).json({ ok: false, error: "Missing command" });
      return;
    }

    if (command === "set_window_setting" && args) {
      const key = String(args.key ?? "");
      const value = String(args.value ?? "");
      if (
        (key === "run_at_start" || key === "run_at_start_in_tray") &&
        value === "true"
      ) {
        const partner =
          key === "run_at_start" ? "run_at_start_in_tray" : "run_at_start";
        await runPythonCli("set_setting", { key: partner, value: "false" });
      }
    }

    const { pyCommand, pyArgs } = mapCommandAndArgs(command, args);
    const result = await runPythonCli(pyCommand, pyArgs);
    res.json(result);
  });

  app.get("/api/asset", (req, res) => {
    const rawPath = req.query.path;
    if (typeof rawPath !== "string" || !rawPath.trim()) {
      res.status(400).send("Missing path");
      return;
    }

    const resolved = path.resolve(rawPath);
    const ext = path.extname(resolved).toLowerCase();
    const inDataDir = resolved.startsWith(DATA_DIR + path.sep);

    if (!inDataDir && !ALLOWED_IMAGE_EXTS.has(ext)) {
      res.status(403).send("Forbidden asset type");
      return;
    }

    if (!fs.existsSync(resolved) || !fs.statSync(resolved).isFile()) {
      res.status(404).send("Asset not found");
      return;
    }

    res.sendFile(resolved);
  });

  const isProd = process.env.NODE_ENV === "production";
  if (!isProd) {
    const { createServer: createViteServer } = await import("vite");
    const vite = await createViteServer({
      root: __dirname,
      server: { middlewareMode: true },
      appType: "spa",
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, "dist");
    app.use(express.static(distDir));
    app.get("*", (_req, res) => {
      res.sendFile(path.join(distDir, "index.html"));
    });
  }

  app.listen(PORT, HOST, () => {
    console.log(`Dorwy server listening on http://${HOST}:${PORT}`);
  });
}

startServer().catch((err) => {
  console.error("Failed to start Dorwy server:", err);
  process.exit(1);
});
