import "./sites.js";
import { describeFormat, getSettings } from "./lib.js";

const MAX_ACTIVE = 3; // the server's default MAX_DOWNLOADS_PER_IP
const INFO_TTL = 4 * 60_000; // the server caches for 5 minutes
const MAX_MEDIA = 30;
const MIN_MEDIA_BYTES = 50_000;

// Everything below that reads then writes storage runs one at a time.
let tail = Promise.resolve();
function locked(fn) {
  const run = tail.then(fn);
  tail = run.catch(() => {});
  return run;
}

const session = chrome.storage.session;
const load = async (key, fallback) => (await session.get(key))[key] ?? fallback;

// --- Server ---------------------------------------------------------------

async function getInfo(rawUrl) {
  const url = supportedUrl(rawUrl);
  if (!url) throw new Error("That link isn't supported.");
  const { server } = await getSettings();
  const key = `info:${server}|${url}`;
  const cached = await load(key);
  if (cached && Date.now() - cached.at < INFO_TTL) return cached.info;

  let res;
  try {
    res = await fetch(`${server}/api/info`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
      credentials: "omit",
      signal: AbortSignal.timeout(28_000),
    });
  } catch (err) {
    throw new Error(
      err.name === "TimeoutError"
        ? "The server took too long to respond."
        : `Couldn't reach the server at ${server}. Is it running?`,
    );
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || !body?.formats) {
    throw new Error(body?.error?.message ?? "The server gave an unexpected answer.");
  }
  const info = {
    url,
    title: body.title,
    thumbnail: body.thumbnail,
    duration: body.duration,
    uploader: body.uploader,
    formats: body.formats.map(describeFormat),
  };
  await locked(async () => {
    // Drop stale entries so session storage can't fill up.
    const all = await session.get(null);
    const stale = Object.keys(all).filter(
      (k) => k.startsWith("info:") && Date.now() - all[k].at >= INFO_TTL,
    );
    await session.remove(stale);
    await session.set({ [key]: { at: Date.now(), info } });
  });
  return info;
}

// --- Download queue -------------------------------------------------------
// `jobs` maps Chrome download ids to what we started them for. `queue` holds
// jobs that wait for a free slot on the server.

async function enqueue({ url: rawUrl, formatId, title, label, resumable }) {
  const url = supportedUrl(rawUrl);
  if (!url || !/^[\w.+-]{1,64}$/.test(formatId)) throw new Error("That link isn't supported.");
  const job = {
    key: crypto.randomUUID(),
    url,
    formatId,
    title: String(title ?? "Video").slice(0, 300),
    label: String(label ?? "").slice(0, 60),
    resumable: Boolean(resumable),
  };
  return locked(async () => {
    const queue = await load("queue", []);
    queue.push(job);
    await session.set({ queue });
    const started = await pump();
    if (started.has(job.key)) {
      const error = started.get(job.key);
      if (error) throw new Error(error);
      return { queued: false };
    }
    return { queued: true };
  });
}

/** Starts waiting jobs while slots are free. Call only while locked. */
async function pump() {
  const results = new Map();
  const queue = await load("queue", []);
  if (!queue.length) return results;
  const jobs = await load("jobs", {});
  const { server } = await getSettings();
  const running = await chrome.downloads.search({ state: "in_progress" });
  let active = running.filter((d) => jobs[d.id]).length;
  while (queue.length && active < MAX_ACTIVE) {
    const job = queue.shift();
    const params = new URLSearchParams({ url: job.url, format_id: job.formatId });
    try {
      const id = await chrome.downloads.download({ url: `${server}/api/download?${params}` });
      jobs[id] = job;
      active++;
      results.set(job.key, null);
    } catch (err) {
      results.set(job.key, err.message);
      await setFailed(true);
    }
  }
  await session.set({ queue, jobs });
  return results;
}

async function saveMedia(url) {
  if (!/^https?:\/\//i.test(url)) throw new Error("That file can't be downloaded directly.");
  await chrome.downloads.download({ url });
  return { queued: false };
}

async function retry(id) {
  const [item] = await chrome.downloads.search({ id });
  if (!item) throw new Error("That download is no longer in the list.");
  if (item.canResume) return chrome.downloads.resume(id);
  const job = (await load("jobs", {}))[id];
  const result = await (job ? enqueue(job) : saveMedia(item.url));
  await chrome.downloads.erase({ id });
  return result;
}

chrome.downloads.onChanged.addListener((delta) => {
  if (!delta.state || delta.state.current === "in_progress") return;
  locked(async () => {
    const jobs = await load("jobs", {});
    if (!jobs[delta.id]) return;
    if (delta.state.current === "interrupted" && delta.error?.current !== "USER_CANCELED") {
      await setFailed(true);
    }
    await pump();
  });
});

chrome.downloads.onErased.addListener((id) =>
  locked(async () => {
    const jobs = await load("jobs", {});
    if (!(id in jobs)) return;
    delete jobs[id];
    await session.set({ jobs });
    await pump();
  }),
);

/** A red "!" on the toolbar icon until the download list is opened. */
async function setFailed(failed) {
  await chrome.action.setBadgeBackgroundColor({ color: failed ? "#b91c1c" : "#0f766e" });
  await chrome.action.setBadgeText({ text: failed ? "!" : "" });
}

// --- Media detection ------------------------------------------------------
// Direct video/audio files on any site. Supported sites go through the server
// instead; their CDNs serve fragments that are useless on their own.

const HANDLED_CDN = /(^|\.)(googlevideo\.com|cdninstagram\.com|fbcdn\.net)$/;
const HANDLED_PAGE = /^https?:\/\/([\w-]+\.)*(youtube|instagram)\.com(\/|$)/;

chrome.webRequest.onResponseStarted.addListener(
  (d) => {
    if (d.tabId < 0 || d.method !== "GET" || (d.statusCode !== 200 && d.statusCode !== 206)) return;
    const header = (name) =>
      d.responseHeaders?.find((h) => h.name.toLowerCase() === name)?.value ?? "";
    const type = header("content-type").split(";")[0].trim().toLowerCase();
    if (!/^(video|audio)\//.test(type)) return;
    if (/mp2t|mpegurl|iso\.segment/.test(type)) return;
    const u = new URL(d.url);
    // Fragments of adaptive streams.
    if (/\.(ts|m4s|cmfv|cmfa|m3u8)$/i.test(u.pathname)) return;
    if (HANDLED_CDN.test(u.hostname) || HANDLED_PAGE.test(d.initiator ?? "")) return;
    const size =
      Number(header("content-range").match(/\/(\d+)$/)?.[1]) ||
      (d.statusCode === 200 && Number(header("content-length"))) ||
      null;
    if (size && size < MIN_MEDIA_BYTES) return;
    addMedia(d.tabId, { url: d.url, type, size });
  },
  { urls: ["http://*/*", "https://*/*"], types: ["media", "xmlhttprequest", "object", "other"] },
  ["responseHeaders"],
);

function addMedia(tabId, media) {
  return locked(async () => {
    const key = `media:${tabId}`;
    const list = await load(key, []);
    if (list.length >= MAX_MEDIA || list.some((m) => m.url === media.url)) return;
    list.push(media);
    await session.set({ [key]: list });
    await chrome.action.setBadgeText({ tabId, text: String(list.length) }).catch(() => {});
  });
}

const clearMedia = (tabId) =>
  locked(async () => {
    await session.remove(`media:${tabId}`);
    // A per-tab text would otherwise hide the "!" of a failed download.
    await chrome.action.setBadgeText({ tabId, text: null }).catch(() => {});
  });

chrome.webRequest.onBeforeRequest.addListener(
  (d) => {
    if (d.tabId >= 0 && d.documentLifecycle !== "prerender") clearMedia(d.tabId);
  },
  { urls: ["http://*/*", "https://*/*"], types: ["main_frame"] },
);
chrome.tabs.onRemoved.addListener(clearMedia);

// --- Context menu ---------------------------------------------------------

const YT = ["*://*.youtube.com/*", "*://youtu.be/*"];
const SITES = [...YT, "*://*.instagram.com/*"];

chrome.runtime.onInstalled.addListener(async () => {
  await chrome.contextMenus.removeAll();
  chrome.contextMenus.create({
    id: "link",
    title: "Download this video",
    contexts: ["link"],
    targetUrlPatterns: SITES,
  });
  chrome.contextMenus.create({
    id: "page",
    title: "Download this page's video",
    contexts: ["page", "video"],
    documentUrlPatterns: SITES,
  });
  chrome.contextMenus.create({
    id: "media",
    title: "Download this media file",
    contexts: ["video", "audio"],
    targetUrlPatterns: ["http://*/*", "https://*/*"],
  });
  await setFailed(false);
});

chrome.contextMenus.onClicked.addListener((info) => {
  if (info.menuItemId === "media") {
    saveMedia(info.srcUrl).catch(() => setFailed(true));
    return;
  }
  const url = info.menuItemId === "link" ? info.linkUrl : (info.frameUrl ?? info.pageUrl);
  chrome.windows.create({
    url: `popup.html?${new URLSearchParams({ url })}`,
    type: "popup",
    width: 420,
    height: 600,
  });
});

// --- Messages from the popup, the download list and the in-page button ----

const handlers = {
  info: (m) => getInfo(m.url),
  download: (m) => enqueue(m),
  saveMedia: (m) => saveMedia(m.url),
};
// Not for content scripts, which share a process with web pages.
const trusted = {
  media: (m) => load(`media:${m.tabId}`, []),
  state: async () => ({ queue: await load("queue", []), jobs: await load("jobs", {}) }),
  retry: (m) => retry(m.id),
  clearFailed: () => setFailed(false),
  unqueue: (m) =>
    locked(async () => {
      const queue = await load("queue", []);
      await session.set({ queue: queue.filter((j) => j.key !== m.key) });
    }),
};

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  const own = sender.url?.startsWith(chrome.runtime.getURL(""));
  const handler =
    (Object.hasOwn(handlers, m?.type) && handlers[m.type]) ||
    (own && Object.hasOwn(trusted, m?.type) && trusted[m.type]);
  if (!handler) return;
  Promise.resolve()
    .then(() => handler(m))
    .then(
      (data) => reply({ ok: true, data }),
      (err) => reply({ ok: false, error: err.message }),
    );
  return true;
});
