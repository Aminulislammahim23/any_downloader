// Which links the server can handle. Mirrors backend/app/urls.py.
// Loaded both as a content script and as a module, so it exports a global.
globalThis.supportedUrl = function supportedUrl(raw) {
  let u;
  try {
    u = new URL(raw);
  } catch {
    return null;
  }
  if (u.protocol !== "http:" && u.protocol !== "https:") return null;
  const host = u.hostname;
  const path = u.pathname;
  if (/^((www|m|music)\.)?youtube\.com$/.test(host) || /^(www\.)?youtu\.be$/.test(host)) {
    let id = "";
    if (host.endsWith("youtu.be")) id = path.replace(/^\/+|\/+$/g, "");
    else if (path.replace(/\/+$/, "") === "/watch") id = u.searchParams.get("v") ?? "";
    else id = path.match(/^\/(?:shorts|live|embed|v)\/([^/]+)\/?$/)?.[1] ?? "";
    return /^[\w-]{11}$/.test(id) ? `https://www.youtube.com/watch?v=${id}` : null;
  }
  if (/^((www|m)\.)?instagram\.com$/.test(host)) {
    const m = path.match(/^(?:\/[\w.]+)?\/(p|reels?|tv)\/([\w-]{5,64})\/?$/);
    return m ? `https://www.instagram.com/${m[1] === "reels" ? "reel" : m[1]}/${m[2]}/` : null;
  }
  return null;
};
