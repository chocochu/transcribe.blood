#!/usr/bin/env bun
// Local Bun dev server with auto-rebuild and SSE live reload for site/.
// Usage: bun site/dev.mjs [port]
import { existsSync, realpathSync, statSync, watch } from "node:fs";
import { extname, join, resolve } from "node:path";
import { resolveSafePath } from "./vendor/serve.mjs";

const siteDir = import.meta.dir;
const distDir = join(siteDir, "dist");
const port = process.argv[2] !== undefined ? Number(process.argv[2]) : 4174;
if (!Number.isInteger(port) || port < 0 || port > 65535) {
  throw new Error(`invalid port: ${process.argv[2]}`);
}

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".wasm": "application/wasm",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".mp3": "audio/mpeg",
  ".xml": "application/xml; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
  ".sh": "text/plain; charset=utf-8",
  ".tsv": "text/tab-separated-values; charset=utf-8",
};

const DEV_EVENTS_PATH = "/__bw_dev/events";
const DEV_SCRIPT = `<script>(()=>{const es=new EventSource("${DEV_EVENTS_PATH}");es.addEventListener("reload",()=>location.reload());})();</script>`;
const encoder = new TextEncoder();
const clients = new Set();

function broadcast(event, data = "reload") {
  const chunk = encoder.encode(`event: ${event}\ndata: ${data}\n\n`);
  for (const ctrl of clients) {
    try {
      ctrl.enqueue(chunk);
    } catch {
      clients.delete(ctrl);
    }
  }
}

function injectDevScript(html) {
  const idx = html.toLowerCase().lastIndexOf("</body>");
  return idx === -1 ? html + DEV_SCRIPT : html.slice(0, idx) + DEV_SCRIPT + html.slice(idx);
}

function tryRealFile(candidate, realRoot) {
  try {
    const real = realpathSync(candidate);
    const prefix = realRoot.endsWith("/") ? realRoot : realRoot + "/";
    if (real !== realRoot && !real.startsWith(prefix)) return { kind: "forbidden" };
    const st = statSync(real);
    if (st.isDirectory()) return { kind: "dir", path: real };
    if (st.isFile()) return { kind: "file", path: real };
    return { kind: "forbidden" };
  } catch (err) {
    const code = err && err.code;
    if (code === "ENOENT" || code === "ENOTDIR") return { kind: "missing" };
    return { kind: "forbidden" };
  }
}

const bloodEnv = {
  ...process.env,
  PATH: `${process.env.HOME}/.blood/bin:${process.env.PATH ?? ""}`,
};

async function runCmd(cmd) {
  const proc = Bun.spawn(cmd, {
    cwd: siteDir,
    env: bloodEnv,
    stdout: "inherit",
    stderr: "inherit",
  });
  return (await proc.exited) === 0;
}

// Rebuild modes: "assets" (render only) < "pages" (recompile pages) < "full" (WASM + pages)
const RANK = { assets: 1, pages: 2, full: 3 };
let building = false;
let queuedMode = null;
let debounceTimer = null;

async function rebuild(mode) {
  building = true;
  const started = performance.now();
  let ok = false;
  try {
    const hasWasm = existsSync(join(siteDir, "target", "replay.wasm"));
    const hasPages = existsSync(join(siteDir, "target", "pages"));
    const effective = mode === "full" || !hasWasm ? "full" : mode === "pages" || !hasPages ? "pages" : "assets";
    console.log(`[dev] rebuilding (${effective})...`);
    if (effective === "full") {
      ok = await runCmd(["bash", "build.sh"]);
    } else if (effective === "pages") {
      ok = (await runCmd(["blood", "--frozen", "build", "pages.main", "-o", "target/pages"]))
        && (await runCmd(["target/pages", "dist"]));
    } else {
      ok = await runCmd(["target/pages", "dist"]);
    }
    const ms = Math.round(performance.now() - started);
    if (ok) {
      console.log(`[dev] rebuilt (${effective}) in ${ms} ms -> reloading ${clients.size} client(s)`);
      broadcast("reload");
    } else {
      console.error(`[dev] rebuild (${effective}) failed after ${ms} ms`);
    }
  } finally {
    building = false;
    if (queuedMode) {
      const next = queuedMode;
      queuedMode = null;
      rebuild(next);
    }
  }
}

function scheduleRebuild(mode) {
  if (!queuedMode || RANK[mode] > RANK[queuedMode]) queuedMode = mode;
  if (debounceTimer) clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => {
    debounceTimer = null;
    if (!building && queuedMode) {
      const next = queuedMode;
      queuedMode = null;
      rebuild(next);
    }
  }, 120);
}

if (!existsSync(join(distDir, "index.html"))) {
  const ok = await runCmd(["bash", "build.sh"]);
  if (!ok) process.exit(1);
}

const watchers = [
  watch(join(siteDir, "replay"), { recursive: true }, () => scheduleRebuild("full")),
  watch(join(siteDir, "pages"), { recursive: true }, () => scheduleRebuild("pages")),
  watch(join(siteDir, "public"), { recursive: true }, () => scheduleRebuild("assets")),
  watch(join(siteDir, "vendor"), { recursive: true }, () => scheduleRebuild("assets")),
  watch(join(siteDir, "styles.css"), () => scheduleRebuild("assets")),
];

const headers = {
  "Cache-Control": "no-store",
  "X-Content-Type-Options": "nosniff",
};

const server = Bun.serve({
  port,
  hostname: "127.0.0.1",
  idleTimeout: 0,
  async fetch(req) {
    const pathname = new URL(req.url).pathname;
    if (req.method === "GET" && pathname === DEV_EVENTS_PATH) {
      let ctrl;
      const cleanup = () => {
        if (!ctrl) return;
        clients.delete(ctrl);
        try { ctrl.close(); } catch {}
        ctrl = null;
      };
      const stream = new ReadableStream({
        start(c) {
          ctrl = c;
          clients.add(c);
          c.enqueue(encoder.encode(": connected\n\n"));
          req.signal?.addEventListener("abort", cleanup, { once: true });
        },
        cancel: cleanup,
      });
      return new Response(stream, {
        headers: {
          "Content-Type": "text/event-stream; charset=utf-8",
          "Connection": "keep-alive",
          ...headers,
        },
      });
    }

    let realRoot;
    try {
      realRoot = realpathSync(resolve(distDir));
    } catch {
      return new Response("rebuilding...", { status: 503, headers });
    }

    const checked = resolveSafePath(realRoot, req.url);
    if (checked.status !== 200 || !checked.path) {
      return new Response(checked.status === 400 ? "bad request" : "forbidden", { status: checked.status, headers });
    }

    let hit = tryRealFile(checked.path, realRoot);
    if (hit.kind === "dir") hit = tryRealFile(join(hit.path, "index.html"), realRoot);
    if (hit.kind === "forbidden") return new Response("forbidden", { status: 403, headers });

    if (hit.kind !== "file") {
      const nf = tryRealFile(join(realRoot, "404.html"), realRoot);
      if (nf.kind === "file") {
        const html = injectDevScript(await Bun.file(nf.path).text());
        return new Response(html, { status: 404, headers: { "Content-Type": MIME[".html"], ...headers } });
      }
      return new Response("not found", { status: 404, headers });
    }

    const ct = MIME[extname(hit.path).toLowerCase()] || "application/octet-stream";
    const body = ct.startsWith("text/html")
      ? injectDevScript(await Bun.file(hit.path).text())
      : Bun.file(hit.path);
    return new Response(body, { headers: { "Content-Type": ct, ...headers } });
  },
});

const shutdown = () => {
  for (const w of watchers) w.close();
  for (const ctrl of clients) {
    try { ctrl.close(); } catch {}
  }
  clients.clear();
  server.stop(true);
  process.exit(0);
};
process.once("SIGINT", shutdown);
process.once("SIGTERM", shutdown);

console.log(`transcribe.blood dev server (Bun ${Bun.version}) -> http://127.0.0.1:${server.port}/`);
console.log("watching site/{pages,replay,public,styles.css} for live reload");
