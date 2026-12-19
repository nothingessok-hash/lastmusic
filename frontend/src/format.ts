export function formatTime(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) {
    return "0:00";
  }
  const total = Math.floor(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${minutes}:${String(secs).padStart(2, "0")}`;
}

export function formatTotalDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds <= 0) {
    return "0 min";
  }
  const total = Math.round(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  if (hours > 0) {
    return minutes > 0 ? `${hours} hr ${minutes} min` : `${hours} hr`;
  }
  if (minutes > 0) {
    return `${minutes} min`;
  }
  return `${total} sec`;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

const PROVIDER_LABELS: Record<string, string> = {
  upload: "Upload",
  direct: "Direct file link",
  internet_archive: "Internet Archive",
  youtube: "YouTube",
  vimeo: "Vimeo",
  soundcloud: "SoundCloud",
  spotify: "Spotify",
};

export function providerLabel(provider: string): string {
  return PROVIDER_LABELS[provider] ?? provider;
}

export function trackSourceLabel(provider: string): string {
  if (provider === "upload") {
    return "Upload";
  }
  return `Import · ${providerLabel(provider)}`;
}

const BROWSER_MIME_BY_EXTENSION: Record<string, string> = {
  mp3: "audio/mpeg",
  wav: "audio/wav",
  flac: "audio/flac",
  ogg: "audio/ogg",
  oga: "audio/ogg",
};

export function canBrowserPlay(file: File): { ok: boolean; message?: string } {
  const extension = file.name.split(".").pop()?.toLowerCase() ?? "";
  const mime = BROWSER_MIME_BY_EXTENSION[extension];
  if (!mime) {
    return {
      ok: false,
      message: "Only MP3, WAV, FLAC, and OGG files are supported.",
    };
  }
  const audio = document.createElement("audio");
  if (!audio.canPlayType(mime)) {
    return {
      ok: false,
      message: `This browser cannot play ${extension.toUpperCase()} files. Convert the file to MP3 or WAV first.`,
    };
  }
  return { ok: true };
}
