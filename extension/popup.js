import "./sites.js";
import { ask, el, formatBytes, formatDuration } from "./lib.js";

const $ = (id) => document.getElementById(id);
let request = 0;

$("downloads").onclick = () => chrome.tabs.create({ url: chrome.runtime.getURL("downloads.html") });
$("settings").onclick = () => chrome.runtime.openOptionsPage();
$("form").onsubmit = (e) => {
  e.preventDefault();
  show($("url").value.trim());
};

function note(text, error) {
  $("result").replaceChildren(el("p", { className: error ? "error" : "muted", textContent: text, style: "margin-top:12px" }));
}

async function show(url) {
  const mine = ++request;
  note("Getting formats…");
  try {
    const info = await ask({ type: "info", url });
    if (mine === request) render(info);
  } catch (err) {
    if (mine === request) note(err.message, true);
  }
}

function render(info) {
  const details = [info.uploader, info.duration != null && formatDuration(info.duration)];
  $("result").replaceChildren(
    el(
      "div",
      { className: "row video" },
      info.thumbnail && el("img", { src: info.thumbnail, alt: "", referrerPolicy: "no-referrer" }),
      el(
        "div",
        { className: "grow" },
        el("p", { textContent: info.title }),
        el("p", { className: "small muted", textContent: details.filter(Boolean).join(" · ") }),
      ),
    ),
    el("ul", { className: "list" }, ...info.formats.map((f) => formatRow(info, f))),
  );
}

function formatRow(info, f) {
  return downloadRow(f.label, [f.ext, f.size].filter(Boolean).join(" · "), {
    type: "download",
    url: info.url,
    formatId: f.id,
    title: info.title,
    label: `${f.label} ${f.ext}`,
    resumable: f.resumable,
  });
}

function downloadRow(name, detail, message) {
  const status = el("p", { className: "small muted clip", textContent: detail });
  const button = el("button", { textContent: "Download", ariaLabel: `Download ${name} ${detail}` });
  button.onclick = async () => {
    button.disabled = true;
    try {
      const { queued } = await ask(message);
      button.textContent = queued ? "Queued" : "Started";
    } catch (err) {
      button.disabled = false;
      status.className = "small error";
      status.textContent = err.message;
    }
  };
  return el(
    "li",
    {},
    el("div", { className: "grow" }, el("p", { className: "clip", textContent: name, title: name }), status),
    button,
  );
}

function fileName(url) {
  const { pathname, hostname } = new URL(url);
  const last = pathname.split("/").pop();
  try {
    return decodeURIComponent(last) || hostname;
  } catch {
    return last;
  }
}

const given = new URLSearchParams(location.search).get("url");
if (given) {
  $("url").value = given;
  show(given);
} else {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const url = tab?.url && supportedUrl(tab.url);
  if (url) {
    $("url").value = url;
    show(url);
  }
  const media = tab ? await ask({ type: "media", tabId: tab.id }) : [];
  $("media").hidden = !media.length;
  $("media-list").replaceChildren(
    ...media.map((m) =>
      downloadRow(
        fileName(m.url),
        [m.type, m.size && formatBytes(m.size), new URL(m.url).hostname].filter(Boolean).join(" · "),
        { type: "saveMedia", url: m.url },
      ),
    ),
  );
  if (!url && !media.length) note("No video found on this page yet. Play it first, or paste a link.");
}
