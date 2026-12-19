import type { CSSProperties } from "react";
import { formatTime, providerLabel } from "../format";
import { usePlayer } from "../player/PlayerContext";
import { Equalizer } from "./Equalizer";
import {
  IconExternal,
  IconMute,
  IconNext,
  IconPause,
  IconPlay,
  IconPrev,
  IconStop,
  IconVolume,
} from "./Icons";
import { TrackArtwork } from "./TrackArtwork";

export function PlayerBar() {
  const {
    currentTrack,
    queue,
    currentIndex,
    isPlaying,
    currentTime,
    duration,
    volume,
    muted,
    error,
    externalKey,
    togglePlay,
    stop,
    next,
    previous,
    seek,
    setVolumeValue,
    toggleMute,
  } = usePlayer();

  const isExternal = Boolean(currentTrack?.is_external);
  const canControlAudio = Boolean(currentTrack) && !isExternal;
  const rangeMax = isExternal ? 0 : Math.max(duration || 0, currentTrack?.duration ?? 0, 0);
  const rangeValue = Math.min(Math.max(currentTime, 0), rangeMax);
  const progressPercent = rangeMax > 0 ? Math.min(100, Math.max(0, (rangeValue / rangeMax) * 100)) : 0;
  const effectivelyMuted = muted || volume === 0;
  const volumePercent = effectivelyMuted ? 0 : Math.min(100, Math.max(0, volume * 100));
  const hasNext = currentIndex >= 0 && currentIndex < queue.length - 1;
  const iframeHeight = Math.min(currentTrack?.embed_height ?? 200, 280);
  const trackKey = currentTrack?.id ?? "empty";

  return (
    <footer className="player-bar" aria-label="Music player">
      <div className="player-shell">
        {isExternal && currentTrack?.embed_url && (
          <div className="external-player">
            <div className="external-head">
              <span className="mono">
                <strong>EMBED LINK</strong> · {providerLabel(currentTrack.provider)}
              </span>
              {currentTrack.original_url && (
                <a href={currentTrack.original_url} target="_blank" rel="noreferrer">
                  <IconExternal size={13} /> Original signal
                </a>
              )}
            </div>
            <iframe
              key={`${currentTrack.id}-${externalKey}`}
              src={currentTrack.embed_url}
              title={`${currentTrack.title} — ${providerLabel(currentTrack.provider)} player`}
              height={iframeHeight}
              allow="autoplay; encrypted-media; picture-in-picture; fullscreen; clipboard-write"
              allowFullScreen
              referrerPolicy="strict-origin-when-cross-origin"
            />
            <p className="muted small">
              Playback stays inside the provider&apos;s official player. Audio is not downloaded.
            </p>
          </div>
        )}

        <div className="player-main">
          <div className="player-now">
            <div className={`player-art-wrap${isPlaying && !isExternal ? " is-live" : ""}`}>
              <TrackArtwork
                key={trackKey}
                url={currentTrack?.artwork_url ?? null}
                alt=""
                className="artwork-player"
              />
              {isPlaying && !isExternal && <Equalizer active bars={4} className="player-eq" />}
            </div>
            <div className="player-now-text" key={`${trackKey}-copy`}>
              <span className="player-kicker mono">
                {isExternal
                  ? "EXTERNAL TRANSMISSION"
                  : currentTrack
                    ? "NOW PLAYING // NODE 07"
                    : "DECK // STANDBY"}
              </span>
              <strong title={currentTrack?.title ?? undefined}>
                {currentTrack?.title ?? "No signal selected"}
              </strong>
              <span className="player-artist">
                {currentTrack
                  ? `${currentTrack.artist}${
                      isExternal ? ` · ${providerLabel(currentTrack.provider)} embed` : ""
                    }`
                  : "Choose a recording from the archive."}
              </span>
            </div>
          </div>

          <div className="player-controls">
            <button
              type="button"
              className="icon-button"
              onClick={previous}
              disabled={!currentTrack}
              aria-label="Previous track"
              title="Previous track"
            >
              <IconPrev size={17} />
            </button>
            <button
              type="button"
              className="player-toggle"
              onClick={togglePlay}
              disabled={!canControlAudio}
              aria-label={isPlaying ? "Pause" : "Play"}
              title={isExternal ? "Use the controls inside the embedded player" : "Play or pause"}
            >
              {isPlaying ? <IconPause size={21} /> : <IconPlay size={21} />}
            </button>
            <button
              type="button"
              className="icon-button"
              onClick={next}
              disabled={!hasNext}
              aria-label="Next track"
              title="Next track"
            >
              <IconNext size={17} />
            </button>
            <button
              type="button"
              className="icon-button stop-button"
              onClick={stop}
              disabled={!currentTrack}
              aria-label="Stop"
              title={isExternal ? "Close the embedded player" : "Stop playback"}
            >
              <IconStop size={14} />
            </button>
          </div>

          <div className="player-progress">
            <span className="time mono" aria-label="Current time">
              {formatTime(isExternal ? 0 : currentTime)}
            </span>
            <input
              className="range-neon"
              style={{ "--fill": `${progressPercent}%` } as CSSProperties}
              type="range"
              min={0}
              max={rangeMax}
              step={0.1}
              value={rangeValue}
              onChange={(event) => seek(Number(event.target.value))}
              disabled={!canControlAudio || rangeMax <= 0}
              aria-label="Playback position"
            />
            <span className="time mono" aria-label="Total duration">
              {isExternal ? "EXT" : formatTime(rangeMax)}
            </span>
          </div>

          <div className="player-volume">
            <button
              type="button"
              className="icon-button"
              onClick={toggleMute}
              aria-pressed={effectivelyMuted}
              aria-label={effectivelyMuted ? "Unmute" : "Mute"}
              title={effectivelyMuted ? "Unmute" : "Mute"}
            >
              {effectivelyMuted ? <IconMute size={17} /> : <IconVolume size={17} />}
            </button>
            <input
              className="range-neon volume-range"
              style={{ "--fill": `${volumePercent}%` } as CSSProperties}
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={muted ? 0 : volume}
              onChange={(event) => setVolumeValue(Number(event.target.value))}
              aria-label="Volume"
            />
          </div>
        </div>

        {error && (
          <div className="player-error" role="alert">
            {error}
          </div>
        )}
      </div>
    </footer>
  );
}
