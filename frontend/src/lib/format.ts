import type { Format } from "./api";

export function formatDuration(seconds: number): string {
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const mm = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(mm).padStart(2, "0")}:${ss}` : `${mm}:${ss}`;
}

function formatBytes(bytes: number): string {
  if (bytes < 1e6) return `${Math.max(1, Math.round(bytes / 1e3))} KB`;
  if (bytes < 1e9) return `${(bytes / 1e6).toFixed(bytes < 1e7 ? 1 : 0)} MB`;
  return `${(bytes / 1e9).toFixed(2)} GB`;
}

export function formatSize(f: Format): string {
  if (f.filesize) return formatBytes(f.filesize);
  if (f.filesize_approx) return `~${formatBytes(f.filesize_approx)}`;
  return "Unknown size";
}

/** Served through ffmpeg, so there is a pause before the first byte. */
export function needsPreparing(f: Format): boolean {
  return f.needs_merge || f.format_id === "audio-mp3";
}

export function formatLabel(f: Format): string {
  if (f.resolution === "audio") return "Audio only";
  if (f.resolution === "original") return "Original";
  return f.fps && f.fps > 30 ? `${f.resolution} ${Math.round(f.fps)}fps` : f.resolution;
}

export function audioLabel(f: Format): string {
  if (f.has_audio) return "Yes";
  return f.needs_merge ? "Yes (merged)" : "No audio";
}
