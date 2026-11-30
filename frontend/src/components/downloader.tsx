"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import { fetchInfo, type Format, type VideoInfo } from "@/lib/api";
import { needsPreparing } from "@/lib/format";
import { ResultCard, ResultSkeleton } from "./result-card";

type State =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "done"; info: VideoInfo; url: string };

const TOAST_MS = 6000;

export function Downloader() {
  const [url, setUrl] = useState("");
  const [state, setState] = useState<State>({ status: "idle" });
  const [toast, setToast] = useState<{ text: string; id: number } | null>(null);
  const request = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => () => request.current?.abort(), []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), TOAST_MS);
    return () => clearTimeout(timer);
  }, [toast]);

  function notify(text: string) {
    setToast((prev) => ({ text, id: (prev?.id ?? 0) + 1 }));
  }

  async function search(event: FormEvent) {
    event.preventDefault();
    const query = url.trim();
    if (!query) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setState({ status: "loading" });
    try {
      const info = await fetchInfo(query, controller.signal);
      if (!controller.signal.aborted) setState({ status: "done", info, url: query });
    } catch (err) {
      if (controller.signal.aborted) return;
      setState({ status: "error", message: (err as Error).message });
    }
  }

  async function paste() {
    try {
      setUrl((await navigator.clipboard.readText()).trim());
    } catch {
      // Denied, or not a secure context (plain http on a LAN address).
      notify("Clipboard isn't available. Long-press the field to paste.");
    }
    input.current?.focus();
  }

  function onDownload(f: Format) {
    notify(
      needsPreparing(f)
        ? "Download started. The file is being prepared, so it may take a moment to appear."
        : "Download started.",
    );
  }

  const loading = state.status === "loading";

  return (
    <>
      <form onSubmit={search} className="flex flex-col gap-2 sm:flex-row">
        <label htmlFor="url" className="sr-only">
          Video link
        </label>
        <input
          ref={input}
          id="url"
          type="text"
          inputMode="url"
          autoCapitalize="none"
          autoCorrect="off"
          autoComplete="off"
          spellCheck={false}
          required
          maxLength={2048}
          placeholder="https://www.youtube.com/watch?v=…"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          className="h-12 min-w-0 rounded-lg border border-neutral-300 bg-white px-4 text-base sm:flex-1 placeholder:text-neutral-500 focus:outline-2 focus:outline-offset-1 focus:outline-teal-600 dark:border-neutral-700 dark:bg-neutral-900"
        />
        <button
          type="button"
          onClick={paste}
          className="h-12 rounded-lg border border-neutral-300 px-4 font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-600 sm:hidden dark:border-neutral-700"
        >
          Paste from clipboard
        </button>
        <button
          type="submit"
          disabled={loading}
          className="h-12 rounded-lg bg-teal-700 px-6 font-medium text-white hover:bg-teal-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-600 disabled:opacity-60"
        >
          {loading ? "Searching…" : "Search"}
        </button>
      </form>

      <section className="mt-8" aria-live="polite" aria-busy={loading}>
        {loading && <ResultSkeleton />}
        {state.status === "error" && (
          <p
            role="alert"
            className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200"
          >
            {state.message}
          </p>
        )}
        {state.status === "done" && (
          <ResultCard info={state.info} url={state.url} onDownload={onDownload} />
        )}
      </section>

      <div
        role="status"
        className="pointer-events-none fixed inset-x-0 bottom-6 z-10 flex justify-center px-4"
      >
        {toast && (
          <p
            key={toast.id}
            className="max-w-md rounded-lg bg-neutral-900 px-4 py-3 text-sm text-white shadow-lg dark:bg-neutral-100 dark:text-neutral-900"
          >
            {toast.text}
          </p>
        )}
      </div>
    </>
  );
}
