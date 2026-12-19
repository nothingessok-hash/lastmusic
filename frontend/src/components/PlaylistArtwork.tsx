interface PlaylistArtworkProps {
  playlistId: string;
  name: string;
  trackCount: number;
  className?: string;
}

function hashValue(value: string): number {
  let hash = 0;
  for (let index = 0; index < value.length; index += 1) {
    hash = (hash * 31 + value.charCodeAt(index)) >>> 0;
  }
  return hash;
}

function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "//";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return `${words[0][0]}${words[1][0]}`.toUpperCase();
}

export function PlaylistArtwork({
  playlistId,
  name,
  trackCount,
  className = "",
}: PlaylistArtworkProps) {
  const hash = hashValue(`${playlistId}:${name}`);
  const variant = hash % 5;
  const code = (hash % 4096).toString(16).toUpperCase().padStart(3, "0");

  return (
    <div className={`playlist-art variant-${variant} ${className}`.trim()} aria-hidden="true">
      <span className="playlist-art-grid" />
      <span className="playlist-art-orbit" />
      <span className="playlist-art-mark">{initials(name)}</span>
      <span className="playlist-art-code mono">COL/{code}</span>
      <span className="playlist-art-count mono">
        {String(trackCount).padStart(2, "0")} TRK
      </span>
      <span className="playlist-art-bars">
        <i />
        <i />
        <i />
        <i />
        <i />
      </span>
    </div>
  );
}
