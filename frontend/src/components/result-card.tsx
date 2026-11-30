import Image from "next/image";
import { useState } from "react";
import { downloadUrl, type Format, type VideoInfo } from "@/lib/api";
import { audioLabel, formatDuration, formatLabel, formatSize, needsPreparing } from "@/lib/format";

const CARD =
  "overflow-hidden rounded-xl border border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-900";
const THUMB = "relative aspect-video w-full shrink-0 overflow-hidden bg-neutral-200 sm:w-64 sm:rounded-lg dark:bg-neutral-800";

type Props = { info: VideoInfo; url: string; onDownload: (f: Format) => void };

export function ResultCard({ info, url, onDownload }: Props) {
  // Remember which thumbnail failed, so that a new search gets a fresh try.
  const [broken, setBroken] = useState<string | null>(null);
  const details = [
    info.uploader,
    info.duration != null && formatDuration(info.duration),
    info.source === "youtube" ? "YouTube" : "Instagram",
  ].filter(Boolean);

  return (
    <article className={CARD}>
      <div className="flex flex-col sm:flex-row sm:gap-5 sm:p-5">
        <div className={THUMB}>
          {info.thumbnail && info.thumbnail !== broken && (
            <Image
              src={info.thumbnail}
              alt=""
              fill
              loading="lazy"
              sizes="(min-width: 640px) 256px, 100vw"
              className="object-contain"
              onError={() => setBroken(info.thumbnail)}
            />
          )}
        </div>
        <div className="min-w-0 p-4 sm:p-0">
          <h2 className="line-clamp-3 text-lg font-semibold break-words">{info.title}</h2>
          <p className="mt-1 text-sm break-words text-neutral-600 dark:text-neutral-400">
            {details.join(" · ")}
          </p>
        </div>
      </div>

      <table className="block w-full text-sm sm:table">
        <caption className="sr-only">Available formats</caption>
        <thead className="hidden border-y border-neutral-200 text-left text-neutral-600 sm:table-header-group dark:border-neutral-800 dark:text-neutral-400">
          <tr>
            {["Quality", "Type", "Size", "Audio"].map((h) => (
              <th key={h} scope="col" className="px-5 py-2 font-medium">
                {h}
              </th>
            ))}
            <th scope="col">
              <span className="sr-only">Download</span>
            </th>
          </tr>
        </thead>
        <tbody className="block space-y-3 p-4 pt-0 sm:table-row-group">
          {info.formats.map((f) => (
            <FormatRow key={f.format_id} format={f} url={url} onDownload={onDownload} />
          ))}
        </tbody>
      </table>
    </article>
  );
}

function FormatRow({ format: f, url, onDownload }: { format: Format } & Omit<Props, "info">) {
  const cell = "px-0 sm:table-cell sm:px-5 sm:py-3";
  return (
    <tr className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-neutral-200 p-4 sm:table-row sm:border-0 sm:border-b sm:p-0 sm:last:border-b-0 dark:border-neutral-800">
      <th scope="row" className={`${cell} w-full text-left font-semibold sm:w-auto`}>
        {formatLabel(f)}
        {needsPreparing(f) && (
          <span className="block text-xs font-normal text-neutral-600 dark:text-neutral-400">
            {f.needs_merge ? "Merged" : "Converted"} on download; brief wait first
          </span>
        )}
      </th>
      <td className={`${cell} uppercase`}>{f.ext}</td>
      <td className={`${cell} whitespace-nowrap tabular-nums`}>{formatSize(f)}</td>
      <td className={`${cell} whitespace-nowrap`}>
        <span className="sm:hidden">Audio: </span>
        {audioLabel(f)}
      </td>
      <td className={`${cell} mt-2 w-full sm:mt-0 sm:w-auto sm:text-right`}>
        {/* A normal navigation: the attachment response leaves this page in place. */}
        <a
          href={downloadUrl(url, f.format_id)}
          onClick={() => onDownload(f)}
          aria-label={`Download ${formatLabel(f)} ${f.ext.toUpperCase()}`}
          className="block rounded-md border border-teal-700 px-4 py-2 text-center font-medium text-teal-800 hover:bg-teal-700 hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-600 sm:inline-block dark:border-teal-500 dark:text-teal-300 dark:hover:bg-teal-700 dark:hover:text-white"
        >
          Download
        </a>
      </td>
    </tr>
  );
}

export function ResultSkeleton() {
  const bar = "rounded bg-neutral-200 dark:bg-neutral-800";
  return (
    <div className={`${CARD} animate-pulse motion-reduce:animate-none`}>
      <span className="sr-only">Loading video details</span>
      <div className="flex flex-col sm:flex-row sm:gap-5 sm:p-5">
        <div className={THUMB} />
        <div className="flex-1 space-y-3 p-4 sm:p-0">
          <div className={`${bar} h-5 w-4/5`} />
          <div className={`${bar} h-4 w-2/5`} />
        </div>
      </div>
      <div className="space-y-3 p-4 sm:p-5">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className={`${bar} h-10`} />
        ))}
      </div>
    </div>
  );
}
