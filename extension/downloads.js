import { ask, el, formatBytes } from "./lib.js";

const $ = (id) => document.getElementById(id);
const ERRORS = {
  SERVER_FORBIDDEN: "The server refused this file.",
  SERVER_UNAUTHORIZED: "The server refused this file.",
  SERVER_BAD_CONTENT: "The file is no longer available.",
  SERVER_FAILED: "The server couldn't deliver this file.",
  SERVER_UNREACHABLE: "The server couldn't be reached.",
  NETWORK_FAILED: "The connection was lost.",
  NETWORK_DISCONNECTED: "The connection was lost.",
  NETWORK_TIMEOUT: "The connection timed out.",
  NETWORK_SERVER_DOWN: "The server isn't running.",
  FILE_NO_SPACE: "The disk is full.",
  FILE_ACCESS_DENIED: "Chrome can't write to the download folder.",
  USER_CANCELED: "Canceled.",
  USER_SHUTDOWN: "Chrome was closed.",
};

let tab = "all";
const seen = new Map(); // id -> { bytes, at, speed }
const rows = new Map(); // key -> { node, signature }

function speedOf(d) {
  const now = performance.now();
  const last = seen.get(d.id);
  if (d.state !== "in_progress" || d.paused) {
    seen.delete(d.id);
    return 0;
  }
  if (!last) {
    seen.set(d.id, { bytes: d.bytesReceived, at: now, speed: 0 });
    return 0;
  }
  const seconds = (now - last.at) / 1000;
  if (seconds < 0.5) return last.speed;
  const current = Math.max(0, d.bytesReceived - last.bytes) / seconds;
  const speed = last.speed ? last.speed * 0.6 + current * 0.4 : current;
  seen.set(d.id, { bytes: d.bytesReceived, at: now, speed });
  return speed;
}

function kind(d) {
  if (d.state === "in_progress") return "active";
  return d.state === "complete" ? "done" : "failed";
}

function eta(seconds) {
  if (seconds < 60) return `${Math.ceil(seconds)}s left`;
  if (seconds < 3600) return `${Math.ceil(seconds / 60)} min left`;
  return `${(seconds / 3600).toFixed(1)} h left`;
}

function statusText(d, job, speed) {
  const got = formatBytes(d.bytesReceived);
  if (d.state === "complete") return d.exists === false ? "Finished, but the file was moved or deleted" : `Finished · ${formatBytes(d.fileSize > 0 ? d.fileSize : d.bytesReceived)}`;
  if (d.state === "interrupted") return ERRORS[d.error] ?? `Failed (${d.error})`;
  if (d.paused) return `Paused · ${got}`;
  if (!d.bytesReceived) return job ? "Preparing on the server…" : "Starting…";
  const parts = [d.totalBytes > 0 ? `${got} of ${formatBytes(d.totalBytes)}` : got];
  if (speed) parts.push(`${formatBytes(speed)}/s`);
  if (speed && d.totalBytes > 0) parts.push(eta((d.totalBytes - d.bytesReceived) / speed));
  return parts.join(" · ");
}

function act(label, fn) {
  const button = el("button", { textContent: label });
  button.onclick = async () => {
    button.disabled = true;
    $("message").textContent = "";
    try {
      await fn();
    } catch (err) {
      $("message").textContent = err.message;
    }
    button.disabled = false;
    refresh();
  };
  return button;
}

function actions(d, job) {
  const { downloads } = chrome;
  if (d.state === "in_progress") {
    const out = [];
    if (d.paused) out.push(act("Resume", () => downloads.resume(d.id)));
    // Merged and converted files are dropped by the server when paused.
    else if (!job || job.resumable) out.push(act("Pause", () => downloads.pause(d.id)));
    out.push(act("Cancel", () => downloads.cancel(d.id)));
    return out;
  }
  const out = [];
  if (d.state === "complete" && d.exists !== false) {
    out.push(act("Show in folder", () => downloads.show(d.id)));
  }
  if (d.state === "interrupted" && (d.canResume || /^https?:/.test(d.url))) {
    out.push(act(d.canResume ? "Resume" : "Retry", () => ask({ type: "retry", id: d.id })));
  }
  out.push(act("Remove", () => downloads.erase({ id: d.id })));
  return out;
}

/** Rebuilds a row's buttons only when they change, so focus and clicks survive. */
function row(key, { name, status, buttons, signature, progress, failed }) {
  let r = rows.get(key);
  if (!r) {
    r = {
      name: el("p", { className: "clip" }),
      status: el("p", { className: "small" }),
      buttons: el("span", { className: "row" }),
      bar: el("progress", { max: 1, ariaLabel: "Progress" }),
    };
    r.node = el(
      "div",
      { className: "item" },
      el("div", { className: "row" }, el("div", { className: "grow" }, r.name, r.status), r.buttons),
      r.bar,
    );
    rows.set(key, r);
  }
  r.name.textContent = r.name.title = name;
  r.status.textContent = status;
  r.status.className = failed ? "small error" : "small muted";
  r.bar.hidden = progress === undefined;
  if (progress == null) r.bar.removeAttribute("value");
  else r.bar.value = progress;
  if (r.signature !== signature) {
    r.signature = signature;
    r.buttons.replaceChildren(...buttons());
  }
  return r.node;
}

let refreshing = false;
async function refresh() {
  if (refreshing) return;
  refreshing = true;
  try {
    const [items, { queue, jobs }] = await Promise.all([
      chrome.downloads.search({ orderBy: ["-startTime"], limit: 100 }),
      ask({ type: "state" }),
    ]);
    const nodes = [];
    if (tab === "all" || tab === "active") {
      for (const job of queue) {
        nodes.push(
          row(job.key, {
            name: job.title,
            status: `${job.label} · Waiting for a free slot`,
            signature: "queued",
            buttons: () => [act("Cancel", () => ask({ type: "unqueue", key: job.key }))],
          }),
        );
      }
    }
    for (const d of items) {
      const speed = speedOf(d);
      if (tab !== "all" && tab !== kind(d)) continue;
      const job = jobs[d.id];
      const active = d.state === "in_progress";
      nodes.push(
        row(d.id, {
          // A refused download is named after the error page, not the video.
          name: (d.state === "interrupted" && job?.title) || d.filename.split(/[\\/]/).pop() || job?.title || d.url,
          status: statusText(d, job, speed),
          failed: d.state === "interrupted" && d.error !== "USER_CANCELED",
          progress: active ? (d.totalBytes > 0 ? d.bytesReceived / d.totalBytes : null) : undefined,
          signature: [d.state, d.paused, d.canResume, d.exists].join(),
          buttons: () => actions(d, job),
        }),
      );
    }
    if (!nodes.length) nodes.push(el("p", { className: "muted", textContent: "Nothing here yet." }));
    const list = $("list");
    if (nodes.length !== list.children.length || nodes.some((n, i) => n !== list.children[i])) {
      list.replaceChildren(...nodes);
    }
  } catch (err) {
    $("message").textContent = err.message;
  } finally {
    refreshing = false;
  }
}

$("tabs").onclick = (e) => {
  const chosen = e.target.dataset.tab;
  if (!chosen) return;
  tab = chosen;
  for (const b of $("tabs").querySelectorAll("[data-tab]")) b.ariaPressed = String(b.dataset.tab === tab);
  refresh();
};
// The list is Chrome's own download history, so this clears it there too.
$("clear").onclick = async () => {
  if (!confirm("Remove all finished downloads from Chrome's list? The files stay on disk.")) return;
  await chrome.downloads.erase({ state: "complete" });
  refresh();
};

ask({ type: "clearFailed" }).catch(() => {});
refresh();
setInterval(() => document.hidden || refresh(), 1000);
