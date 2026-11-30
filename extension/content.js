// The "Download" button that appears on a video under the pointer.
(() => {
  const HIDE_MS = 2000;
  const MIN_W = 200;
  const MIN_H = 110;

  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; font: 13px/1.4 system-ui, sans-serif; }
    .box { position: fixed; z-index: 2147483647; color: #171717; }
    .main { display: block; margin-left: auto; padding: 7px 12px; border: 0; border-radius: 7px;
      background: #0f766e; color: #fff; font-weight: 600; cursor: pointer;
      box-shadow: 0 2px 8px #0006; }
    .main:hover { background: #115e59; }
    button:focus-visible { outline: 2px solid #5eead4; outline-offset: 2px; }
    .panel { margin-top: 6px; width: 270px; max-height: 320px; overflow: auto; padding: 6px;
      border-radius: 9px; background: #fff; box-shadow: 0 6px 24px #0007; }
    .panel[hidden] { display: none; }
    .note { margin: 0; padding: 8px; }
    .error { color: #991b1b; }
    .row { display: flex; gap: 8px; width: 100%; padding: 8px; border: 0; border-radius: 6px;
      background: none; color: inherit; text-align: left; cursor: pointer; }
    .row:hover:not(:disabled) { background: #f0fdfa; }
    .row:disabled { opacity: .6; cursor: default; }
    .row b { flex: 1; font-weight: 600; }
    @media (prefers-color-scheme: dark) {
      .box { color: #f5f5f5; }
      .panel { background: #171717; }
      .row:hover:not(:disabled) { background: #134e4a; }
      .error { color: #fca5a5; }
    }`;

  let enabled = true;
  let ui = null; // { host, box, panel }
  let target = null; // { video, page } or { video, file }
  let hideTimer = 0;
  let lastMove = 0;
  let request = 0;

  const alive = () => Boolean(chrome.runtime?.id); // false once the extension is reloaded

  function make(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function build() {
    const host = document.createElement("any-downloader");
    const root = host.attachShadow({ mode: "closed" }); // the page can't reach the buttons
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(CSS);
    root.adoptedStyleSheets = [sheet];
    const box = make("div", "box");
    const main = make("button", "main", "↓ Download");
    const panel = make("div", "panel");
    panel.hidden = true;
    panel.setAttribute("aria-live", "polite");
    box.append(main, panel);
    root.append(box);
    // Don't let clicks and keys reach the player underneath.
    for (const type of ["click", "dblclick", "pointerdown", "mousedown", "keydown", "keyup"]) {
      box.addEventListener(type, (e) => {
        if (type === "keydown" && e.key === "Escape") closePanel();
        e.stopPropagation();
      });
    }
    main.addEventListener("click", (e) => e.isTrusted && onMain());
    document.documentElement.append(host);
    ui = { host, box, panel };
  }

  function videoAt(x, y) {
    for (const video of document.querySelectorAll("video")) {
      const r = video.getBoundingClientRect();
      if (r.width < MIN_W || r.height < MIN_H) continue;
      if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return video;
    }
    return null;
  }

  /** What the button on this video would download, or null. */
  function resolve(video) {
    const host = location.hostname;
    const site = /(^|\.)(youtube|instagram)\.com$/.test(host);
    if (!site) {
      const src = video.currentSrc || video.src;
      return /^https?:/.test(src) ? { video, file: src } : null;
    }
    const here = supportedUrl(location.href);
    // Previews in lists belong to the link around them, not to the page.
    const preview =
      host.endsWith("youtube.com") && video.closest("#inline-preview-player, ytd-video-preview");
    if (here && !preview) return { video, page: here };
    for (let node = video.parentElement, i = 0; node && i < 14; node = node.parentElement, i++) {
      const links = new Set();
      for (const a of node.querySelectorAll("a[href]")) {
        const url = supportedUrl(a.href);
        if (url) links.add(url);
      }
      // Several different posts: we have climbed past this video's own card.
      if (links.size > 1) return null;
      if (links.size === 1) return { video, page: [...links][0] };
    }
    return null;
  }

  function place() {
    const r = target.video.getBoundingClientRect();
    const right = Math.max(8, innerWidth - Math.min(r.right, innerWidth) + 10);
    ui.box.style.right = `${right}px`;
    ui.box.style.top = `${Math.max(8, Math.min(r.top + 10, innerHeight - 60))}px`;
  }

  function hide() {
    if (ui) ui.host.remove();
    ui = null;
    target = null;
    request++;
  }

  function closePanel() {
    if (!ui) return;
    ui.panel.hidden = true;
    request++;
  }

  function scheduleHide() {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      if (!ui?.panel.hidden) return; // an open panel stays until dismissed
      hide();
    }, HIDE_MS);
  }

  const key = (t) => t.page ?? t.file;

  document.addEventListener(
    "pointermove",
    (e) => {
      if (!enabled || e.timeStamp - lastMove < 120) return;
      lastMove = e.timeStamp;
      if (!alive()) return hide();
      if (ui && e.composedPath().includes(ui.host)) return clearTimeout(hideTimer);
      const video = videoAt(e.clientX, e.clientY);
      const found = video && resolve(video);
      if (!found) return;
      if (target && (target.video !== video || key(target) !== key(found))) hide();
      if (!ui) build();
      target = found;
      place();
      scheduleHide();
    },
    { passive: true, capture: true },
  );
  addEventListener(
    "pointerdown",
    (e) => {
      if (ui && !ui.panel.hidden && !e.composedPath().includes(ui.host)) hide();
    },
    true,
  );
  addEventListener("scroll", () => target && place(), { passive: true, capture: true });

  function note(text, error) {
    const p = make("p", error ? "note error" : "note", text);
    ui.panel.hidden = false;
    ui.panel.replaceChildren(p);
  }

  async function ask(message) {
    if (!alive()) throw new Error("The extension was updated. Reload this page.");
    const res = await chrome.runtime.sendMessage(message);
    if (!res?.ok) throw new Error(res?.error ?? "Something went wrong. Please try again.");
    return res.data;
  }

  async function onMain() {
    if (!ui.panel.hidden) return closePanel();
    const mine = ++request;
    const { page, file } = target;
    try {
      if (file) {
        note("Starting…");
        await ask({ type: "saveMedia", url: file });
        if (mine === request) note("Download started.");
        return;
      }
      note("Getting formats…");
      const info = await ask({ type: "info", url: page });
      if (mine === request) ui.panel.replaceChildren(...info.formats.map((f) => row(info, f)));
    } catch (err) {
      if (mine === request) note(err.message, true);
    }
  }

  function row(info, f) {
    const button = make("button", "row");
    const size = make("span", "", f.size);
    button.append(make("b", "", f.label), make("span", "", f.ext), size);
    button.addEventListener("click", async (e) => {
      if (!e.isTrusted) return;
      button.disabled = true;
      try {
        const { queued } = await ask({
          type: "download",
          url: info.url,
          formatId: f.id,
          title: info.title,
          label: `${f.label} ${f.ext}`,
          resumable: f.resumable,
        });
        size.textContent = queued ? "Queued" : "Started";
      } catch (err) {
        if (ui) note(err.message, true);
      }
    });
    return button;
  }

  chrome.storage.sync.get({ button: true }).then((s) => (enabled = s.button));
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "sync" || !changes.button) return;
    enabled = changes.button.newValue ?? true;
    if (!enabled) hide();
  });
})();
