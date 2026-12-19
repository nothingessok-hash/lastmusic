import type {
  ImportJob,
  ImportJobAccepted,
  ImportResult,
  MediaPreview,
  PlaylistDetail,
  PlaylistSummary,
  Track,
} from "./types";

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

function extractMessage(payload: unknown, status: number): string {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = (payload as { detail?: unknown }).detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) =>
          item && typeof item === "object" && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : "",
        )
        .filter(Boolean);
      if (messages.length > 0) {
        return messages.join(" ");
      }
    }
  }
  return `The request failed (HTTP ${status}).`;
}

export function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return "Something went wrong. Try again.";
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (
    init.body !== undefined &&
    !(init.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError(
      "Could not reach the music server. Make sure the backend is running.",
      0,
      "network_error",
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let payload: unknown = null;
  const text = await response.text();
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const code =
      payload && typeof payload === "object" && "code" in payload
        ? String((payload as { code: unknown }).code)
        : undefined;
    throw new ApiError(extractMessage(payload, response.status), response.status, code);
  }

  return payload as T;
}

const idPart = (value: string) => encodeURIComponent(value);

export function listTracks(): Promise<Track[]> {
  return apiRequest<Track[]>("/api/tracks");
}

export function getTrack(trackId: string): Promise<Track> {
  return apiRequest<Track>(`/api/tracks/${idPart(trackId)}`);
}

export function uploadTrack(file: File, playlistId?: string): Promise<Track> {
  const form = new FormData();
  form.append("file", file);
  if (playlistId) {
    form.append("playlist_id", playlistId);
  }
  return apiRequest<Track>("/api/tracks/upload", { method: "POST", body: form });
}

export function deleteTrack(trackId: string): Promise<void> {
  return apiRequest<void>(`/api/tracks/${idPart(trackId)}`, { method: "DELETE" });
}

export function listPlaylists(): Promise<PlaylistSummary[]> {
  return apiRequest<PlaylistSummary[]>("/api/playlists");
}

export function getPlaylist(playlistId: string): Promise<PlaylistDetail> {
  return apiRequest<PlaylistDetail>(`/api/playlists/${idPart(playlistId)}`);
}

export function createPlaylist(name: string): Promise<PlaylistSummary> {
  return apiRequest<PlaylistSummary>("/api/playlists", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export function renamePlaylist(
  playlistId: string,
  name: string,
): Promise<PlaylistSummary> {
  return apiRequest<PlaylistSummary>(`/api/playlists/${idPart(playlistId)}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
  });
}

export function deletePlaylist(playlistId: string): Promise<void> {
  return apiRequest<void>(`/api/playlists/${idPart(playlistId)}`, {
    method: "DELETE",
  });
}

export function addTrackToPlaylist(
  playlistId: string,
  trackId: string,
): Promise<PlaylistDetail> {
  return apiRequest<PlaylistDetail>(
    `/api/playlists/${idPart(playlistId)}/tracks`,
    {
      method: "POST",
      body: JSON.stringify({ track_id: trackId }),
    },
  );
}

export function removeTrackFromPlaylist(
  playlistId: string,
  trackId: string,
): Promise<PlaylistDetail> {
  return apiRequest<PlaylistDetail>(
    `/api/playlists/${idPart(playlistId)}/tracks/${idPart(trackId)}`,
    { method: "DELETE" },
  );
}

export function reorderPlaylist(
  playlistId: string,
  trackIds: string[],
): Promise<PlaylistDetail> {
  return apiRequest<PlaylistDetail>(
    `/api/playlists/${idPart(playlistId)}/order`,
    {
      method: "PUT",
      body: JSON.stringify({ track_ids: trackIds }),
    },
  );
}

export function importMusic(
  url: string,
  playlistId: string,
): Promise<ImportResult> {
  return apiRequest<ImportResult>("/api/import", {
    method: "POST",
    body: JSON.stringify({ url, playlist_id: playlistId }),
  });
}

export function previewImport(url: string): Promise<MediaPreview> {
  return apiRequest<MediaPreview>("/api/import/preview", {
    method: "POST",
    body: JSON.stringify({ url }),
  });
}

export function createImportJob(
  url: string,
  playlistId: string,
): Promise<ImportJobAccepted> {
  return apiRequest<ImportJobAccepted>("/api/import/jobs", {
    method: "POST",
    body: JSON.stringify({ url, playlist_id: playlistId }),
  });
}

export function getImportJob(jobId: string): Promise<ImportJob> {
  return apiRequest<ImportJob>(`/api/import/jobs/${idPart(jobId)}`);
}

export function confirmExternalImport(
  url: string,
  playlistId: string,
): Promise<ImportResult> {
  return apiRequest<ImportResult>("/api/import/external", {
    method: "POST",
    body: JSON.stringify({ url, playlist_id: playlistId }),
  });
}
