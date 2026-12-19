import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { getErrorMessage, listPlaylists, listTracks } from "../api";
import { Equalizer } from "../components/Equalizer";
import {
  IconArrowUpRight,
  IconImport,
  IconLibrary,
  IconPlay,
  IconPlaylist,
  IconSignalMark,
  IconUpload,
} from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { PlaylistArtwork } from "../components/PlaylistArtwork";
import { TrackArtwork } from "../components/TrackArtwork";
import { TrackCard } from "../components/TrackCard";
import { formatTime, formatTotalDuration, providerLabel } from "../format";
import { usePlayer } from "../player/PlayerContext";
import { readFavoriteIds, readRecentTrackIds, toggleFavoriteId } from "../preferences";
import type { PlaylistSummary, Track } from "../types";

export function HomePage() {
  const { playTrack, currentTrack, isPlaying } = usePlayer();
  const [tracks, setTracks] = useState<Track[]>([]);
  const [playlists, setPlaylists] = useState<PlaylistSummary[]>([]);
  const [favoriteIds, setFavoriteIds] = useState<string[]>([]);
  const [recentIds, setRecentIds] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setFavoriteIds(readFavoriteIds());
    setRecentIds(readRecentTrackIds());
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([listTracks(), listPlaylists()])
      .then(([trackData, playlistData]) => {
        if (!active) return;
        setTracks(trackData);
        setPlaylists(playlistData);
      })
      .catch((requestError: unknown) => {
        if (active) setError(getErrorMessage(requestError));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const trackById = useMemo(() => new Map(tracks.map((track) => [track.id, track])), [tracks]);

  const recentTracks = useMemo(
    () => recentIds.map((id) => trackById.get(id)).filter((track): track is Track => Boolean(track)),
    [recentIds, trackById],
  );
  const favoriteTracks = useMemo(
    () =>
      favoriteIds
        .map((id) => trackById.get(id))
        .filter((track): track is Track => Boolean(track)),
    [favoriteIds, trackById],
  );

  const featured = recentTracks[0] ?? tracks[0] ?? null;
  const displayRecent = recentTracks.length > 0 ? recentTracks.slice(0, 4) : tracks.slice(0, 4);
  const newestPlaylists = useMemo(
    () =>
      [...playlists]
        .sort((left, right) => right.created_at.localeCompare(left.created_at))
        .slice(0, 4),
    [playlists],
  );
  const totalDuration = tracks.reduce((total, track) => total + (track.duration ?? 0), 0);
  const localCount = tracks.filter((track) => !track.is_external).length;
  const externalCount = tracks.length - localCount;

  function handleFavorite(trackId: string) {
    setFavoriteIds(toggleFavoriteId(trackId));
  }

  return (
    <div className="home-page">
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}

      <section className="hero">
        <div className="hero-sky" aria-hidden="true" />
        <div className="hero-grid" aria-hidden="true" />
        <div className="hero-content">
          <p className="eyebrow">
            <span className="status-dot" /> NODE 07 // RECLAIMED TRANSMISSION DECK
          </p>
          <h1>
            The city went quiet.
            <span>The signal stayed.</span>
          </h1>
          <p className="hero-copy">
            A self-hosted music archive grown inside a dead machine. Bring in what you own,
            recover what the old networks left behind, and keep the frequency alive.
          </p>

          <div className="hero-actions">
            <Link className="button-primary" to="/library">
              <IconLibrary size={17} /> Enter the archive
            </Link>
            <Link className="button-ghost" to="/import">
              <IconImport size={17} /> Import a signal
            </Link>
          </div>

          <dl className="hero-stats">
            <div>
              <dt className="mono">STORED SIGNALS</dt>
              <dd>{loading ? "—" : tracks.length}</dd>
            </div>
            <div>
              <dt className="mono">COLLECTIONS</dt>
              <dd>{loading ? "—" : playlists.length}</dd>
            </div>
            <div>
              <dt className="mono">ARCHIVE TIME</dt>
              <dd>{loading ? "—" : formatTotalDuration(totalDuration)}</dd>
            </div>
          </dl>
        </div>

        <aside className="hero-console" aria-label="Featured transmission">
          <div className="console-head mono">
            <span>FEATURED TRANSMISSION</span>
            <span className="console-live">
              <span className="status-dot" /> {loading ? "SYNC" : "01 / READY"}
            </span>
          </div>

          {loading ? (
            <LoadingState label="Reading the archive..." />
          ) : featured ? (
            <div className="featured-signal">
              <TrackArtwork url={featured.artwork_url} alt="" className="artwork-hero" />
              <div className="featured-copy">
                <p className="feat-label mono">
                  {featured.is_external ? "EXTERNAL LINK" : "LOCAL RECORDING"}
                </p>
                <h2>{featured.title}</h2>
                <p className="muted">{featured.artist}</p>
                <p className="mono featured-meta">
                  {providerLabel(featured.provider)} ·{" "}
                  {featured.is_external ? "STREAM" : formatTime(featured.duration)}
                </p>
              </div>
              <button
                type="button"
                className="hero-play"
                onClick={() => playTrack(featured, tracks)}
              >
                <IconPlay size={18} />
                <span>{featured.is_external ? "Load player" : "Play signal"}</span>
                <Equalizer
                  active={currentTrack?.id === featured.id && isPlaying}
                  bars={3}
                />
              </button>
            </div>
          ) : (
            <div className="hero-empty">
              <IconSignalMark size={28} />
              <h2>No signal archived yet</h2>
              <p>Upload a file or import a link to start the first transmission.</p>
              <Link className="text-link" to="/import">
                Open the uplink <IconArrowUpRight size={14} />
              </Link>
            </div>
          )}

          <div className="console-foot mono">
            <span>{localCount} LOCAL / {externalCount} EXTERNAL</span>
            <span className="biome-mark">
              <span className="status-dot" /> BIOME SYNC
            </span>
          </div>
        </aside>
      </section>

      <div className="dashboard-grid">
        <section className="panel section-block">
          <header className="section-head">
            <div>
              <p className="eyebrow">QUEUE MEMORY</p>
              <h2>{recentTracks.length > 0 ? "Recent transmissions" : "New arrivals"}</h2>
            </div>
            <Link className="text-link" to="/library">
              Open archive <IconArrowUpRight size={14} />
            </Link>
          </header>

          {loading ? (
            <LoadingState label="Loading recent signals..." />
          ) : displayRecent.length > 0 ? (
            <div className="track-grid track-grid-compact">
              {displayRecent.map((track) => (
                <TrackCard
                  key={track.id}
                  track={track}
                  isCurrent={currentTrack?.id === track.id}
                  isPlaying={isPlaying}
                  onPlay={(item) => playTrack(item, displayRecent)}
                  favorite={favoriteIds.includes(track.id)}
                  onToggleFavorite={handleFavorite}
                />
              ))}
            </div>
          ) : (
            <div className="empty-state compact">
              <span className="empty-icon">
                <IconSignalMark size={24} />
              </span>
              <div>
                <h3>The archive is quiet</h3>
                <p>No tracks yet. Import a link or upload audio to begin.</p>
              </div>
            </div>
          )}
        </section>

        <section className="panel section-block">
          <header className="section-head">
            <div>
              <p className="eyebrow">SIGNAL MARKS</p>
              <h2>Favorite frequencies</h2>
            </div>
            <IconSignalMark size={19} className="head-icon" />
          </header>

          {loading ? (
            <LoadingState label="Scanning favorites..." />
          ) : favoriteTracks.length > 0 ? (
            <div className="track-grid track-grid-compact">
              {favoriteTracks.slice(0, 4).map((track) => (
                <TrackCard
                  key={track.id}
                  track={track}
                  isCurrent={currentTrack?.id === track.id}
                  isPlaying={isPlaying}
                  onPlay={(item) => playTrack(item, favoriteTracks)}
                  favorite
                  onToggleFavorite={handleFavorite}
                />
              ))}
            </div>
          ) : (
            <div className="empty-state compact">
              <span className="empty-icon">
                <IconSignalMark size={24} />
              </span>
              <div>
                <h3>No marked signals</h3>
                <p>Mark a track with the leaf signal in the library to keep it close.</p>
              </div>
            </div>
          )}
        </section>
      </div>

      <section className="panel section-block">
        <header className="section-head">
          <div>
            <p className="eyebrow">COLLECTION NODES</p>
            <h2>Recent caches</h2>
          </div>
          <Link className="text-link" to="/playlists">
            All playlists <IconArrowUpRight size={14} />
          </Link>
        </header>

        {loading ? (
          <LoadingState label="Indexing collections..." />
        ) : newestPlaylists.length > 0 ? (
          <div className="collection-strip">
            {newestPlaylists.map((playlist) => (
              <Link
                key={playlist.id}
                to={`/playlists/${playlist.id}`}
                className="mini-collection"
              >
                <PlaylistArtwork
                  playlistId={playlist.id}
                  name={playlist.name}
                  trackCount={playlist.track_count}
                  className="playlist-art-mini"
                />
                <span className="mini-collection-copy">
                  <strong>{playlist.name}</strong>
                  <span className="mono">
                    {playlist.track_count} TRK · {formatTotalDuration(playlist.total_duration)}
                  </span>
                </span>
              </Link>
            ))}
          </div>
        ) : (
          <div className="empty-state compact">
            <span className="empty-icon">
              <IconPlaylist size={24} />
            </span>
            <div>
              <h3>No collections yet</h3>
              <p>Create a playlist to give the archive a new shape.</p>
              <Link className="text-link" to="/playlists">
                Forge a playlist <IconArrowUpRight size={14} />
              </Link>
            </div>
          </div>
        )}
      </section>

      <section className="panel protocol-panel">
        <header className="section-head">
          <div>
            <p className="eyebrow">FIELD MANUAL</p>
            <h2>How the archive breathes</h2>
          </div>
          <span className="data-chip mono">AUTONOMOUS / LOCAL</span>
        </header>
        <div className="protocol-grid">
          <div className="protocol-step">
            <span className="protocol-index mono">01</span>
            <IconUpload size={22} />
            <h3>Ingest</h3>
            <p>Bring MP3, WAV, FLAC, or OGG files into the local archive. Tags and art survive.</p>
            <Link className="text-link" to="/library">
              Open ingest bay <IconArrowUpRight size={14} />
            </Link>
          </div>
          <div className="protocol-step">
            <span className="protocol-index mono">02</span>
            <IconImport size={22} />
            <h3>Recover</h3>
            <p>Paste a direct file or a supported platform link. Downloads and embeds are chosen automatically.</p>
            <Link className="text-link" to="/import">
              Open uplink <IconArrowUpRight size={14} />
            </Link>
          </div>
          <div className="protocol-step">
            <span className="protocol-index mono">03</span>
            <IconPlay size={22} />
            <h3>Broadcast</h3>
            <p>Build playlists, then let the persistent deck carry the sound across every page.</p>
            <Link className="text-link" to="/playlists">
              Open collections <IconArrowUpRight size={14} />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
