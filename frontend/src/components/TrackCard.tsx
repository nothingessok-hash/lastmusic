import { Equalizer } from "./Equalizer";
import { IconExternal, IconPause, IconPlay, IconSignalMark, IconTrash } from "./Icons";
import { TrackArtwork } from "./TrackArtwork";
import { formatTime, trackSourceLabel } from "../format";
import type { Track } from "../types";

interface TrackCardProps {
  track: Track;
  isCurrent: boolean;
  isPlaying: boolean;
  onPlay: (track: Track) => void;
  favorite?: boolean;
  onToggleFavorite?: (trackId: string) => void;
  onDelete?: (track: Track) => void;
  deleting?: boolean;
}

export function TrackCard({
  track,
  isCurrent,
  isPlaying,
  onPlay,
  favorite = false,
  onToggleFavorite,
  onDelete,
  deleting = false,
}: TrackCardProps) {
  const active = isCurrent && isPlaying && !track.is_external;
  const playLabel = isCurrent
    ? track.is_external
      ? `Reload ${track.title}`
      : isPlaying
        ? `Pause ${track.title}`
        : `Play ${track.title}`
    : `Play ${track.title}`;

  return (
    <article className={`track-card${isCurrent ? " is-current" : ""}`}>
      <div className="track-card-art">
        <TrackArtwork url={track.artwork_url} alt="" className="artwork-card" />
        <button
          type="button"
          className="track-play"
          onClick={() => onPlay(track)}
          aria-label={playLabel}
          title={playLabel}
        >
          {active ? <IconPause size={22} /> : <IconPlay size={22} />}
        </button>
        {isCurrent && (
          <span className="track-live mono">
            <Equalizer active={active} bars={4} />
            {active ? "LIVE" : "HOLD"}
          </span>
        )}
        {track.is_external && (
          <span className="track-flag mono">
            <IconExternal size={11} /> EXT
          </span>
        )}
      </div>

      <div className="track-card-body">
        <div className="track-card-top">
          <div className="track-card-heading">
            <h3 className="track-card-title" title={track.title}>
              {track.title}
            </h3>
            <p className="track-card-artist">{track.artist}</p>
          </div>
          {onToggleFavorite && (
            <button
              type="button"
              className={`icon-button favorite-button${favorite ? " is-active" : ""}`}
              onClick={() => onToggleFavorite(track.id)}
              aria-label={favorite ? `Remove ${track.title} from favorites` : `Mark ${track.title} as a favorite`}
              aria-pressed={favorite}
              title={favorite ? "Remove signal mark" : "Mark this signal"}
            >
              <IconSignalMark size={16} />
            </button>
          )}
        </div>

        <div className="track-card-meta">
          <span className="track-card-source" title={trackSourceLabel(track.provider)}>
            {track.album ?? trackSourceLabel(track.provider)}
          </span>
          <span className="mono">
            {track.is_external ? "EXTERNAL" : formatTime(track.duration)}
          </span>
        </div>

        {onDelete && (
          <div className="track-card-actions">
            <button
              type="button"
              className="icon-button danger-icon"
              onClick={() => onDelete(track)}
              disabled={deleting}
              aria-label={`Delete ${track.title} from library`}
              title="Delete from library"
            >
              <IconTrash size={15} />
              <span>{deleting ? "Deleting..." : "Delete"}</span>
            </button>
          </div>
        )}
      </div>
    </article>
  );
}
