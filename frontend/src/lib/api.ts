// Mirrors backend/app/schemas.py (see backend/openapi.json).

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");

export type Format = {
  format_id: string;
  ext: string;
  resolution: string;
  fps: number | null;
  filesize: number | null;
  filesize_approx: number | null;
  vcodec: string | null;
  acodec: string | null;
  has_audio: boolean;
  needs_merge: boolean;
  direct_url: string | null;
};

export type VideoInfo = {
  title: string;
  thumbnail: string | null;
  duration: number | null;
  uploader: string | null;
  source: "youtube" | "instagram";
  formats: Format[];
};

/** Throws an Error whose message is safe to show. */
export async function fetchInfo(url: string, signal: AbortSignal): Promise<VideoInfo> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/info`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
      signal,
    });
  } catch (err) {
    if (signal.aborted) throw err;
    throw new Error("Couldn't reach the server. Check your connection and try again.");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || !body) {
    throw new Error(body?.error?.message ?? "Something went wrong. Please try again.");
  }
  return body as VideoInfo;
}

export function downloadUrl(url: string, formatId: string): string {
  return `${API_BASE}/api/download?${new URLSearchParams({ url, format_id: formatId })}`;
}
