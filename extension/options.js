import { getSettings, normalizeServer } from "./lib.js";

const $ = (id) => document.getElementById(id);

function status(text, error) {
  $("status").textContent = text;
  $("status").className = error ? "error" : "muted";
}

const settings = await getSettings();
$("server").value = settings.server;
$("button").checked = settings.button;

$("form").onsubmit = async (e) => {
  e.preventDefault();
  const server = normalizeServer($("server").value);
  if (!server) return status("Enter an address like http://localhost:8000", true);
  await chrome.storage.sync.set({ server, button: $("button").checked });
  $("server").value = server;
  status("Saved. Checking the server…");
  try {
    const res = await fetch(`${server}/api/health`, { credentials: "omit", signal: AbortSignal.timeout(6000) });
    const health = await res.json();
    if (health.status === "ok") status(`Saved. Connected (yt-dlp ${health.yt_dlp_version}).`);
    else status("Saved. The server answers, but ffmpeg or Deno is missing.", true);
  } catch {
    status("Saved, but the server didn't answer.", true);
  }
};
