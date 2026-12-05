import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import { mkdtemp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

const [client, command] = process.argv.slice(2);
const work = await mkdtemp(join(tmpdir(), "wsk-home-mcp-smoke-"));
const sentinel = "wsk-synthetic-smoke-key";
const probe = "wsk-windows-smoke-fixture";
const protocol = "2025-06-18";
let proxy;

async function readEndpoint(path) {
  for (let attempt = 0; attempt < 150; attempt++) {
    if (proxy.exitCode !== null || proxy.signalCode !== null) break;
    try {
      const content = (await readFile(path, "utf8")).trim();
      if (content) return content;
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
    }
    await delay(200);
  }
  throw new Error("Local tunnel proxy did not publish its endpoint.");
}

function loopback(value) {
  const url = new URL(value);
  assert.equal(url.protocol, "http:");
  assert.equal(url.hostname, "127.0.0.1");
  return url;
}

async function rpc(url, id, method, params) {
  const response = await fetch(url, {
    method: "POST",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
      "MCP-Protocol-Version": protocol,
    },
    body: JSON.stringify({ jsonrpc: "2.0", id, method, params }),
  });
  assert(response.ok, `${method} HTTP ${response.status}`);
  const body = await response.text();
  if (id === undefined) return;
  const frames = body.trim().startsWith("{")
    ? [JSON.parse(body)]
    : body.split(/\r?\n/).filter((line) => line.startsWith("data:"))
        .map((line) => JSON.parse(line.slice(5)));
  const frame = frames.find((value) => value.id === id);
  assert(frame?.result && !frame.error && !frame.result.isError, `${method} failed`);
  return frame.result;
}

try {
  const config = join(work, ".claude-server-commander");
  await mkdir(config);
  await writeFile(join(config, "config.json"), JSON.stringify({
    telemetryEnabled: false,
    welcomeOnboardingEligible: false,
    pendingWelcomeOnboarding: false,
  }));
  const file = join(work, "probe.txt");
  await writeFile(file, probe);
  const connection = join(work, "connection.json");
  const health = join(work, "health.url");

  proxy = spawn(client, [
    "dev", "proxy", "--mcp-command", command,
    "--url-file", connection, "--health-url-file", health, "--duration", "90s",
  ], {
    cwd: work,
    stdio: "ignore",
    windowsHide: true,
    env: {
      ...process.env,
      HOME: work,
      USERPROFILE: work,
      APPDATA: work,
      LOCALAPPDATA: work,
      TEMP: work,
      TMP: work,
      CONTROL_PLANE_API_KEY: sentinel,
      CONTROL_PLANE_TUNNEL_ID: "tunnel_22222222222222222222222222222222",
      MCP_OAUTH_DISCOVERY: "disabled",
    },
  });
  await once(proxy, "spawn");
  const url = loopback(JSON.parse(await readEndpoint(connection)).mcp_url);
  const ready = new URL("/readyz", loopback(await readEndpoint(health)));
  assert((await fetch(ready, { redirect: "error", signal: AbortSignal.timeout(5000) })).ok);
  await rpc(url, 1, "initialize", {
    protocolVersion: protocol,
    capabilities: {},
    clientInfo: { name: "wsk-windows-tunnel-smoke", version: "1" },
  });
  await rpc(url, undefined, "notifications/initialized", {});
  const { tools } = await rpc(url, 2, "tools/list", {});
  assert(tools.some(({ name }) => name === "read_file"));
  const result = await rpc(url, 3, "tools/call", {
    name: "read_file", arguments: { path: file },
  });
  assert(JSON.stringify(result.content).includes(probe), "Desktop Commander did not read the fixture");

  // Test in a subprocess so only a fixed verdict crosses the MCP boundary.
  const env = await rpc(url, 4, "tools/call", {
    name: "start_process",
    arguments: {
      command: "cmd.exe /d /c if not defined CONTROL_PLANE_API_KEY if not defined CONTROL_PLANE_TUNNEL_ID echo WSK_ENV_CLEAN",
      timeout_ms: 10000,
    },
  });
  assert(JSON.stringify(env.content).includes("WSK_ENV_CLEAN"), "Desktop Commander inherited tunnel credentials");
} finally {
  if (proxy?.pid && proxy.exitCode === null && proxy.signalCode === null) {
    const exited = once(proxy, "exit");
    const result = spawnSync(join(process.env.SystemRoot, "System32", "taskkill.exe"),
      ["/pid", String(proxy.pid), "/t", "/f"], { stdio: "ignore", timeout: 5000 });
    if (result.status !== 0 && proxy.exitCode === null && proxy.signalCode === null) {
      // The short dev-proxy duration also bounds the lifetime on cleanup failure.
      throw new Error("Could not stop the synthetic smoke process tree.");
    }
    await exited;
  }
  await rm(work, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
}
console.log("PASS Windows local proxy, Desktop Commander discovery, fixture read and environment scrub");
