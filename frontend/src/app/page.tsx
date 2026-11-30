import { Downloader } from "@/components/downloader";

export default function Home() {
  return (
    <div className="mx-auto flex min-h-dvh max-w-3xl flex-col px-4 sm:px-6">
      <main className="flex-1 pt-14 pb-12 sm:pt-24">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Any Downloader</h1>
        <p className="mt-2 mb-6 text-neutral-600 dark:text-neutral-400">
          Paste a YouTube or Instagram video link.
        </p>
        <Downloader />
      </main>
      <footer className="border-t border-neutral-200 py-6 text-sm text-neutral-600 dark:border-neutral-800 dark:text-neutral-400">
        You are responsible for respecting copyright. Only download content you own or that is
        licensed for download.
      </footer>
    </div>
  );
}
