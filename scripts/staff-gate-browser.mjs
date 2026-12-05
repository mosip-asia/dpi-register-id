/**
 * Render the staff entry in headless Chrome and check the portal nav.
 *
 * REGISTER_ID_WEB is the portal origin, usually the Vite dev server.
 */
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

const web = (process.env.REGISTER_ID_WEB ?? "http://127.0.0.1:5173").replace(/\/$/, "");
const chromeBin =
  process.env.CHROME_BIN ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const roleNotice = "This ID has no officer or admin role yet. An admin gives it in Keycloak.";

const failures = [];

function note(name, ok, detail) {
  const line = `${ok ? "ok" : "FAIL"} ${name}${detail ? ` — ${detail}` : ""}`;
  console.log(line);
  if (!ok) failures.push(line);
}

async function main() {
  const profile = await mkdtemp(join(tmpdir(), "rid-staff-gate-"));
  const chrome = spawn(
    chromeBin,
    [
      "--headless=new",
      "--disable-gpu",
      "--no-first-run",
      "--no-default-browser-check",
      "--remote-debugging-port=0",
      `--user-data-dir=${profile}`,
      "about:blank",
    ],
    { stdio: ["ignore", "pipe", "pipe"] },
  );
  let debuggerUrl = "";
  try {
    debuggerUrl = await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("Chrome did not open a debugging port")), 10000);
      const watch = (chunk) => {
        const match = String(chunk).match(/DevTools listening on (ws:\/\/\S+)/);
        if (!match) return;
        clearTimeout(timer);
        resolve(match[1]);
      };
      chrome.stderr.on("data", watch);
      chrome.stdout.on("data", watch);
      chrome.on("exit", (code) => {
        clearTimeout(timer);
        reject(new Error(`Chrome exited before debugging started (${code})`));
      });
    });
    const browser = new Cdp(debuggerUrl);
    await browser.open();
    const { targetId } = await browser.send("Target.createTarget", { url: "about:blank" });
    await browser.close();
    const attached = await attachPage(debuggerUrl, targetId);
    await runCases(attached);
    await attached.close();
  } finally {
    chrome.kill("SIGKILL");
    await rm(profile, { recursive: true, force: true });
  }
  if (failures.length) {
    console.error(`${failures.length} staff-gate browser check(s) failed`);
    process.exit(1);
  }
}

async function attachPage(browserUrl, targetId) {
  const version = await (await fetch(httpFromWs(browserUrl) + "/json/version")).json();
  const socket = version.webSocketDebuggerUrl;
  const browser = new Cdp(socket);
  await browser.open();
  const { sessionId } = await browser.send("Target.attachToTarget", { targetId, flatten: true });
  browser.sessionId = sessionId;
  await browser.send("Page.enable");
  await browser.send("Runtime.enable");
  return browser;
}

function httpFromWs(wsUrl) {
  const url = new URL(wsUrl);
  url.protocol = "http:";
  url.pathname = "";
  url.search = "";
  return url.toString().replace(/\/$/, "");
}

async function runCases(page) {
  await open(page, `${web}/`);
  const nav = await waitFor(
    page,
    `(() => {
      const node = document.querySelector('nav[aria-label="Portal"]');
      if (!node) return null;
      return {
        text: node.innerText,
        hrefs: [...node.querySelectorAll("a")].map((link) => link.getAttribute("href")),
      };
    })()`,
    (value) => Boolean(value && value.hrefs && value.hrefs.length),
  );
  note("portal nav is one Staff link", Boolean(nav) && nav.hrefs.includes("/staff") && nav.text.includes("Staff") && !nav.hrefs.includes("/desk") && !nav.hrefs.includes("/admin"), nav ? nav.hrefs.join(", ") : "nav missing");

  await open(page, `${web}/staff`);
  const signIn = await waitForHref(page);
  note("staff sign-in returns to /staff", signIn.includes("return_to=%2Fstaff") || signIn.includes("return_to=/staff"), signIn);

  for (const path of ["/desk", "/admin"]) {
    await open(page, web + path);
    const landed = await waitForPath(page, "/staff");
    const href = landed ? await waitForHref(page) : "";
    note(`${path} without a session opens the staff sign-in`, landed && (href.includes("return_to=%2Fstaff") || href.includes("return_to=/staff")), landed ? href : await bodySnippet(page));
  }

  await open(page, `${web}/staff?notice=role`);
  const role = await waitForText(page, roleNotice);
  note("role notice is shown", role, role ? "" : await bodySnippet(page));

  await open(page, `${web}/staff?notice=nope`);
  const button = await waitForText(page, "Sign in with your ID number and face");
  const leaked = await evaluate(page, `document.body.innerText.includes(${JSON.stringify(roleNotice)})`);
  note("unknown notice is ignored", button && leaked === false, leaked ? "role sentence rendered" : "");
}

async function open(page, url) {
  const loaded = page.waitForEvent("Page.loadEventFired", 10000);
  await page.send("Page.navigate", { url });
  await loaded;
}

async function waitForHref(page) {
  const found = await waitFor(
    page,
    `document.querySelector('a[href*="desk/login/start"]')?.getAttribute("href") || ""`,
    (value) => Boolean(value),
  );
  return found || "";
}

async function waitForPath(page, path) {
  return Boolean(
    await waitFor(page, "location.pathname", (value) => value === path),
  );
}

async function waitForText(page, text) {
  return Boolean(
    await waitFor(
      page,
      `document.body.innerText.includes(${JSON.stringify(text)})`,
      (value) => value === true,
    ),
  );
}

async function waitFor(page, expression, ready) {
  const deadline = Date.now() + 8000;
  let latest = null;
  while (Date.now() < deadline) {
    latest = await evaluate(page, expression);
    if (ready(latest)) return latest;
    await delay(150);
  }
  return null;
}

async function bodySnippet(page) {
  const text = await evaluate(page, "document.body ? document.body.innerText.slice(0, 240) : ''");
  return String(text).replace(/\s+/g, " ");
}

async function evaluate(page, expression) {
  const reply = await page.send("Runtime.evaluate", { expression, returnByValue: true });
  if (reply.exceptionDetails) {
    throw new Error(reply.exceptionDetails.text || "evaluate failed");
  }
  return reply.result.value;
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

class Cdp {
  constructor(url) {
    this.url = url;
    this.nextId = 1;
    this.pending = new Map();
    this.waiters = [];
    this.sessionId = "";
  }

  open() {
    this.socket = new WebSocket(this.url);
    this.socket.addEventListener("message", (event) => {
      const message = JSON.parse(event.data);
      if (message.id && this.pending.has(message.id)) {
        const { resolve, reject } = this.pending.get(message.id);
        this.pending.delete(message.id);
        if (message.error) reject(new Error(message.error.message));
        else resolve(message.result ?? {});
        return;
      }
      if (message.method) {
        this.waiters = this.waiters.filter((waiter) => {
          if (waiter.method !== message.method) return true;
          waiter.resolve(message.params ?? {});
          return false;
        });
      }
    });
    return new Promise((resolve, reject) => {
      this.socket.addEventListener("open", resolve, { once: true });
      this.socket.addEventListener("error", reject, { once: true });
    });
  }

  send(method, params = {}) {
    const id = this.nextId++;
    const payload = { id, method, params };
    if (this.sessionId) payload.sessionId = this.sessionId;
    this.socket.send(JSON.stringify(payload));
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
    });
  }

  waitForEvent(method, timeoutMs) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error(`timed out waiting for ${method}`)), timeoutMs);
      this.waiters.push({
        method,
        resolve: (params) => {
          clearTimeout(timer);
          resolve(params);
        },
      });
    });
  }

  close() {
    this.socket.close();
    return Promise.resolve();
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
