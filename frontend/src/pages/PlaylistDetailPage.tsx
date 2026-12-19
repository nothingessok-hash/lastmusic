import {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import { Link, useParams } from "react-router-dom";
import {
  addTrackToPlaylist,
  getErrorMessage,
  getPlaylist,
  listTracks,
  removeTrackFromPlaylist,
  reorderPlaylist,
} from "../api";
import { Equalizer } from "../components/Equalizer";
import {
  IconArrowDown,
  IconArrowUp,
  IconExternal,
  IconPause,
  IconPlay,
  IconPlus,
  IconTrash,
} from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { PlaylistArtwork } from "../components/PlaylistArtwork";
import { TrackArtwork } from "../components/TrackArtwork";
import {
  formatTime,
  formatTotalDuration,
  trackSourceLabel,
} from "../format";
import { usePlayer } from "../player/PlayerContext";
import type { PlaylistDetail, Track } from "../types";

export function PlaylistDetailPage() {
  const { playlistId } = useParams<{ playlistId: string }>();
  const { playTrack, playQueue, currentTrack, isPlaying } = usePlayer();

  const [playlist, setPlaylist] = useState<PlaylistDetail | null>(null);
  const [library, setLibrary] = useState<Track[]>([]);
  const [selectedTrackId, setSelectedTrackId] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!playlistId) {
      setLoadError("Playlist not found.");
      setLoading(false);
      return;
    }
    try {
      const [detail, tracks] = await Promise.all([
        getPlaylist(playlistId),
        listTracks(),
      ]);
      setPlaylist(detail);
      setLibrary(tracks);
      setLoadError(null);
    } catch (requestError) {
      setLoadError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, [playlistId]);

  useEffect(() => {
    setLoading(true);
    setPlaylist(null);
    setLoadError(null);
    setNotice(null);
    setActionError(null);
    void load();
  }, [load]);

  const availableTracks = useMemo(() => {
    const existing = new Set(playlist?.tracks.map((track) => track.id) ?? []);
    return library.filter((track) => !existing.has(track.id));
  }, [library, playlist]);

  useEffect(() => {
    if (availableTracks.length === 0) {
      setSelectedTrackId("");
      return;
    }
    setSelectedTrackId((previous) =>
      availableTracks.some((track) => track.id === previous)
        ? previous
        : availableTracks[0].id,
    );
  }, [availableTracks]);

  async function handleAdd() {
    if (!playlistId || !selectedTrackId || busy) return;
    setBusy(true);
    setNotice(null);
    setActionError(null);
    try {
      const updated = await addTrackToPlaylist(playlistId, selectedTrackId);
      setPlaylist(updated);
      const added = updated.tracks.find((track) => track.id === selectedTrackId);
      setNotice(`Added "${added?.title ?? "track"}" to this playlist.`);
    } catch (requestError) {
      setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(track: Track) {
    if (!playlistId || busy) return;
    setBusy(true);
    setNotice(null);
    setActionError(null);
    try {
      const updated = await removeTrackFromPlaylist(playlistId, track.id);
      setPlaylist(updated);
      setNotice(`Removed "${track.title}" from this playlist.`);
    } catch (requestError) {
      setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function handleMove(index: number, direction: -1 | 1) {
    if (!playlist || !playlistId || busy) return;
    const target = index + direction;
    if (target < 0 || target >= playlist.tracks.length) return;

    const ids = playlist.tracks.map((track) => track.id);
    [ids[index], ids[target]] = [ids[target], ids[index]];

    setBusy(true);
    setNotice(null);
    setActionError(null);
    try {
      const updated = await reorderPlaylist(playlistId, ids);
      setPlaylist(updated);
    } catch (requestError) {
      setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return <LoadingState label="Opening collection..." />;
  }

  if (loadError || !playlist) {
    return (
      <div>
        <p className="crumbs">
          <Link to="/playlists">← All playlists</Link>
        </p>
        <div className="error" role="alert">
          {loadError ?? "Playlist not found."}
        </div>
      </div>
    );
  }

  return (
    <div>
      <p className="crumbs">
        <Link to="/playlists">← All collections</Link>
      </p>

      <section className="playlist-hero">
        <PlaylistArtwork
          playlistId={playlist.id}
          name={playlist.name}
          trackCount={playlist.track_count}
          className="playlist-hero-art"
        />
        <div className="playlist-hero-body">
          <p className="eyebrow">COLLECTION NODE // {String(playlist.track_count).padStart(2, "0")}</p>
          <h1>{playlist.name}</h1>
          <p className="playlist-hero-meta">
            <span className="mono">{playlist.track_count} TRACKS</span>
            <span>{formatTotalDuration(playlist.total_duration)}</span>
            <span className="mono">LOCAL + EXTERNAL</span>
          </p>
          <div className="hero-actions">
            <button
              type="button"
              className="button-primary"
              onClick={() => playQueue(playlist.tracks, 0)}
              disabled={playlist.tracks.length === 0 || busy}
              title={
                playlist.tracks[0]?.is_external
                  ? "Starts with an external embed. Press play inside the embed."
                  : "Play the playlist from the first track"
              }
            >
              <IconPlay size={17} /> Play collection
            </button>
          </div>
        </div>
      </section>

      {(notice || actionError) && (
        <div className="feedback page-feedback">
          {notice && (
            <div className="notice" role="status">
              {notice}
            </div>
          )}
          {actionError && (
            <div className="error" role="alert">
              {actionError}
            </div>
          )}
        </div>
      )}

      <section className="panel add-track-panel">
        <div className="section-head">
          <div>
            <p className="eyebrow">PATCH BAY // LIBRARY INPUT</p>
            <h2>Add a track</h2>
          </div>
        </div>
        {library.length === 0 ? (
          <p className="muted">
            Your library is empty. <Link to="/library">Upload music</Link> or{" "}
            <Link to="/import">import a link</Link> first.
          </p>
        ) : availableTracks.length === 0 ? (
          <p className="muted">Every track in your library is already in this playlist.</p>
        ) : (
          <div className="form-row">
            <div className="field grow">
              <label htmlFor="add-track">Track from your library</label>
              <select
                id="add-track"
                value={selectedTrackId}
                onChange={(event) => setSelectedTrackId(event.target.value)}
                disabled={busy}
              >
                {availableTracks.map((track) => (
                  <option key={track.id} value={track.id}>
                    {track.title} — {track.artist}
                    {track.is_external ? " (external embed)" : ""}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              className="primary"
              onClick={() => void handleAdd()}
              disabled={busy || !selectedTrackId}
            >
              <IconPlus size={16} />
              {busy ? "Working..." : "Add to playlist"}
            </button>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="section-head">
          <div>
            <p className="eyebrow">SEQUENCE // TRACK ORDER</p>
            <h2>Tracks</h2>
          </div>
          <span className="data-chip mono">
            {playlist.tracks.length} IN SEQUENCE
          </span>
        </div>

        {playlist.tracks.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon">
              <IconPlus size={28} />
            </span>
            <h3>This collection is empty</h3>
            <p>Add a track above, or upload and import music first.</p>
          </div>
        ) : (
          <div className="track-list">
            {playlist.tracks.map((track, index) => {
              const isCurrent = currentTrack?.id === track.id;
              const active = isCurrent && isPlaying && !track.is_external;
              const playLabel = isCurrent
                ? track.is_external
                  ? `Reload ${track.title}`
                  : isPlaying
                    ? `Pause ${track.title}`
                    : `Play ${track.title}`
                : `Play ${track.title}`;
              return (
                <article
                  key={track.id}
                  className={`track-row${isCurrent ? " is-current" : ""}`}
                >
                  <span className="track-index mono">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <button
                    type="button"
                    className="row-play"
                    onClick={() => playTrack(track, playlist.tracks)}
                    aria-label={playLabel}
                    title={playLabel}
                  >
                    {active ? <IconPause size={17} /> : <IconPlay size={17} />}
                  </button>
                  <TrackArtwork url={track.artwork_url} alt="" className="artwork-row" />
                  <div className="row-main">
                    <h3>
                      {track.title}
                      {track.is_external && (
                        <span className="badge external">
                          <IconExternal size={11} /> External
                        </span>
                      )}
                      {isCurrent && <Equalizer active={active} bars={4} />}
                    </h3>
                    <p>{track.artist}</p>
                  </div>
                  <span className="row-album">{track.album ?? "—"}</span>
                  <span className="row-time mono">
                    {track.is_external ? "EXT" : formatTime(track.duration)}
                  </span>
                  <span className="row-source">{trackSourceLabel(track.provider)}</span>
                  <div className="row-actions">
                    <button
                      type="button"
                      className="icon-button"
                      onClick={() => void handleMove(index, -1)}
                      disabled={busy || index === 0}
                      aria-label={`Move ${track.title} up`}
                      title="Move up"
                    >
                      <IconArrowUp size={15} />
                    </button>
                    <button
                      type="button"
                      className="icon-button"
                      onClick={() => void handleMove(index, 1)}
                      disabled={busy || index === playlist.tracks.length - 1}
                      aria-label={`Move ${track.title} down`}
                      title="Move down"
                    >
                      <IconArrowDown size={15} />
                    </button>
                    <button
                      type="button"
                      className="icon-button danger-icon"
                      onClick={() => void handleRemove(track)}
                      disabled={busy}
                      aria-label={`Remove ${track.title} from this playlist`}
                      title="Remove from playlist"
                    >
                      <IconTrash size={15} />
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
