export const DEFAULTS = { server: "http://localhost:8000", button: true };

export const getSettings = () => chrome.storage.sync.get(DEFAULTS);

/** Origin (plus optional path) of a server address, or null if it isn't one. */
export function normalizeServer(raw) {
  try {
    const u = new URL(raw.trim());
    if (!/^https?:$/.test(u.protocol) || u.username || u.password) return null;
    return (u.origin + u.pathname).replace(/\/+$/, "");
  } catch {
    return null;
  }
}

export function formatBytes(n) {
  if (n < 1e6) return `${Math.max(1, Math.round(n / 1e3))} KB`;
  if (n < 1e9) return `${(n / 1e6).toFixed(n < 1e7 ? 1 : 0)} MB`;
  return `${(n / 1e9).toFixed(2)} GB`;
}

export function formatDuration(seconds) {
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

/** What the popup and the in-page panel need to show and start one format. */
export function describeFormat(f) {
  const size = f.filesize
    ? formatBytes(f.filesize)
    : f.filesize_approx
      ? `~${formatBytes(f.filesize_approx)}`
      : "";
  let label = f.resolution;
  if (label === "audio") label = "Audio";
  else if (label === "original") label = "Original";
  else if (f.fps > 30) label += ` ${Math.round(f.fps)}fps`;
  if (!f.has_audio && !f.needs_merge) label += " (no sound)";
  // Anything that passes through ffmpeg can't be paused for long or resumed.
  return { id: f.format_id, label, ext: f.ext.toUpperCase(), size, resumable: f.filesize != null || f.direct_url != null };
}

/** Asks the background worker; throws an Error whose message can be shown. */
export async function ask(message) {
  const res = await chrome.runtime.sendMessage(message);
  if (!res?.ok) throw new Error(res?.error ?? "Something went wrong. Please try again.");
  return res.data;
}

export function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c != null && c !== false));
  return node;
}
