import { useEffect, useState } from "react";
import { IconWave } from "./Icons";

interface TrackArtworkProps {
  url: string | null;
  alt: string;
  className?: string;
}

export function TrackArtwork({ url, alt, className = "" }: TrackArtworkProps) {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [url]);

  if (!url || failed) {
    return (
      <span className={`artwork placeholder ${className}`} aria-hidden="true">
        <IconWave size={22} />
      </span>
    );
  }

  return (
    <img
      className={`artwork ${className}`}
      src={url}
      alt={alt}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}
