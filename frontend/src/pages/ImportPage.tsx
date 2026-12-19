import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
} from "react";
import { Link } from "react-router-dom";
import {
  createImportJob,
  createPlaylist,
  getErrorMessage,
  getImportJob,
  listPlaylists,
} from "../api";
import { Equalizer } from "../components/Equalizer";
import {
  IconArrowUpRight,
  IconExternal,
  IconImport,
  IconPlay,
  IconPlus,
  IconSignalMark,
  IconStop,
  IconUpload,
} from "../components/Icons";
import { TrackArtwork } from "../components/TrackArtwork";
import { formatTime, providerLabel } from "../format";
import { usePlayer } from "../player/PlayerContext";
import type { ImportJob, ImportResult, PlaylistSummary } from "../types";

export function ImportPage() {
  const { playTrack } = usePlayer();

  const [playlists, setPlaylists] = useState<PlaylistSummary[]>([]);
  const [playlistId, setPlaylistId] = useState("");
  const [loadingPlaylists, setLoadingPlaylists] = useState(true);
  const [playlistsError, setPlaylistsError] = useState<string | null>(null);
  const [showNewPlaylist, setShowNewPlaylist] = useState(false);
  const [newPlaylistName, setNewPlaylistName] = useState("");
  const [creatingPlaylist, setCreatingPlaylist] = useState(false);
  const [playlistError, setPlaylistError] = useState<string | null>(null);

  const [url, setUrl] = useState("");
  const [importing, setImporting] = useState(false);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [job, setJob] = useState<ImportJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);

  const loadPlaylists = useCallback(async (preferredId?: string) => {
    try {
      const data = await listPlaylists();
      setPlaylists(data);
      setPlaylistsError(null);
      setPlaylistId((previous) => {
        const candidate = preferredId ?? previous;
        return data.some((playlist) => playlist.id === candidate)
          ? candidate
          : (data[0]?.id ?? "");
      });
    } catch (requestError) {
      setPlaylistsError(getErrorMessage(requestError));
    } finally {
      setLoadingPlaylists(false);
    }
  }, []);

  useEffect(() => {
    void loadPlaylists();
  }, [loadPlaylists]);

  // Poll the background import job and show its real stages until it finishes.
  useEffect(() => {
    if (!activeJobId) return;
    let stopped = false;
    let timer: number | undefined;
    let failures = 0;
    const targetPlaylistId = playlistId;

    async function poll() {
      if (stopped || !activeJobId) return;
      try {
        const next = await getImportJob(activeJobId);
        if (stopped) return;
        failures = 0;
        setJob(next);

        if (next.status === "completed") {
          setResult(next.result);
          setImporting(false);
          setActiveJobId(null);
          await loadPlaylists(targetPlaylistId);
          return;
        }
        if (next.status === "failed") {
          setError(next.error ?? next.message ?? "The import failed.");
          setImporting(false);
          setActiveJobId(null);
          return;
        }
        if (next.status === "external_only") {
          setError(next.message ?? "This link needs external playback.");
          setImporting(false);
          setActiveJobId(null);
          return;
        }
        timer = window.setTimeout(() => void poll(), 350);
      } catch (requestError) {
        if (stopped) return;
        failures += 1;
        if (failures >= 4) {
          setError(getErrorMessage(requestError));
          setImporting(false);
          setJob(null);
          setActiveJobId(null);
          return;
        }
        timer = window.setTimeout(() => void poll(), 700);
      }
    }

    void poll();
    return () => {
      stopped = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [activeJobId, loadPlaylists, playlistId]);

  async function handleCreatePlaylist() {
    if (creatingPlaylist) return;
    const name = newPlaylistName.trim();
    if (!name) {
      setPlaylistError("Enter a name for the new playlist.");
      return;
    }
    setCreatingPlaylist(true);
    setPlaylistError(null);
    try {
      const created = await createPlaylist(name);
      await loadPlaylists(created.id);
      setPlaylistId(created.id);
      setNewPlaylistName("");
      setShowNewPlaylist(false);
    } catch (requestError) {
      setPlaylistError(getErrorMessage(requestError));
    } finally {
      setCreatingPlaylist(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (importing || creatingPlaylist) return;

    setError(null);
    setResult(null);
    setJob(null);
    setActiveJobId(null);

    const trimmed = url.trim();
    if (!trimmed) {
      setError("Paste a music link first.");
      return;
    }
    if (!playlistId) {
      setError("Create a playlist before importing a track.");
      return;
    }

    setImporting(true);
    try {
      const accepted = await createImportJob(trimmed, playlistId);
      setUrl("");
      setActiveJobId(accepted.job_id);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
      setImporting(false);
    }
  }

  return (
    <div>
      <div className="page-heading">
        <div>
          <p className="eyebrow">UPLINK // IMPORT TERMINAL</p>
          <h1>Import Music</h1>
          <p className="lede">
            Feed the archive a frequency. The terminal identifies the source, recovers authorized
            audio, or links an official external player. Then it stores the signal in a playlist.
          </p>
        </div>
        <span className="data-chip mono">
          <span className="status-dot" /> SSRF GUARD / ON
        </span>
      </div>

      {playlistsError && (
        <div className="error" role="alert">
          {playlistsError}
        </div>
      )}

      {!loadingPlaylists && !playlistsError && playlists.length === 0 && (
        <div className="error" role="alert">
          You need a playlist before importing a track.{" "}
          <Link to="/playlists">Create a playlist</Link> first, or use the new playlist control in
          the terminal.
        </div>
      )}

      <div className="import-layout">
        <section className="panel terminal-panel">
          <div className="terminal-bar">
            <span className="terminal-lights" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            <span className="mono">UPLINK_07 // SECURE CHANNEL</span>
            <span className="terminal-signal mono">
              <Equalizer active={importing} bars={3} /> SIGNAL STABLE
            </span>
          </div>

          <form className="stack" onSubmit={handleSubmit}>
            <div className="terminal-field">
              <span className="terminal-prompt mono" aria-hidden="true">
                &gt;
              </span>
              <div className="terminal-field-copy">
                <label htmlFor="import-url" className="mono">
                  TRANSMISSION SOURCE
                </label>
                <input
                  id="import-url"
                  type="text"
                  inputMode="url"
                  autoComplete="off"
                  spellCheck={false}
                  placeholder="https://source-of-sound..."
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  disabled={importing}
                />
              </div>
            </div>

            <div className="form-row">
              <div className="field grow">
                <div className="field-head">
                  <label htmlFor="import-playlist">Add to playlist</label>
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => {
                      setShowNewPlaylist((open) => !open);
                      setPlaylistError(null);
                    }}
                    disabled={importing || creatingPlaylist}
                    aria-expanded={showNewPlaylist}
                  >
                    <IconPlus size={12} />
                    {showNewPlaylist ? "Cancel" : "New playlist"}
                  </button>
                </div>
                <select
                  id="import-playlist"
                  value={playlistId}
                  onChange={(event) => setPlaylistId(event.target.value)}
                  disabled={importing || creatingPlaylist || playlists.length === 0}
                >
                  {playlists.length === 0 ? (
                    <option value="">No playlists available</option>
                  ) : (
                    playlists.map((playlist) => (
                      <option key={playlist.id} value={playlist.id}>
                        {playlist.name} ({playlist.track_count}{" "}
                        {playlist.track_count === 1 ? "track" : "tracks"})
                      </option>
                    ))
                  )}
                </select>

                {showNewPlaylist && (
                  <div className="playlist-create">
                    <input
                      type="text"
                      value={newPlaylistName}
                      onChange={(event) => setNewPlaylistName(event.target.value)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") {
                          event.preventDefault();
                          void handleCreatePlaylist();
                        }
                      }}
                      placeholder="New playlist name"
                      aria-label="New playlist name"
                      maxLength={100}
                      disabled={creatingPlaylist}
                    />
                    <button
                      type="button"
                      onClick={() => void handleCreatePlaylist()}
                      disabled={creatingPlaylist || !newPlaylistName.trim()}
                    >
                      {creatingPlaylist ? "Creating..." : "Create"}
                    </button>
                  </div>
                )}
                {playlistError && (
                  <span className="field-error" role="alert">
                    {playlistError}
                  </span>
                )}
              </div>

              <button
                type="submit"
                className="primary terminal-submit"
                disabled={
                  importing ||
                  creatingPlaylist ||
                  loadingPlaylists ||
                  playlists.length === 0
                }
              >
                <IconImport size={16} />
                {importing ? "Receiving..." : "Engage import"}
              </button>
            </div>

            {importing && (
              <div className="terminal-log" role="status" aria-live="polite">
                <div className="terminal-log-head">
                  <span className="spinner" aria-hidden="true" />
                  <strong>{job?.status === "queued" ? "QUEUED" : "RECEIVING SIGNAL"}</strong>
                  <span className="mono">
                    {job?.percent !== null && job?.percent !== undefined
                      ? `${job.percent}%`
                      : "SYNC"}
                  </span>
                </div>

                {job?.percent !== null && job?.percent !== undefined && (
                  <div
                    className="progress-track"
                    role="progressbar"
                    aria-label="Download progress"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={job.percent}
                  >
                    <div
                      className="progress-fill"
                      style={{ width: `${job.percent}%` }}
                    />
                  </div>
                )}

                {job?.message && <p className="log-line mono">&gt; {job.message}</p>}

                {job && job.stages.length > 0 && (
                  <ol className="stage-list">
                    {job.stages.map((stage) => (
                      <li key={stage.key} className={`stage-item ${stage.status}`}>
                        <span className="stage-icon" aria-hidden="true">
                          {stage.status === "active" ? (
                            <span className="spinner" />
                          ) : stage.status === "done" ? (
                            "✓"
                          ) : (
                            "✕"
                          )}
                        </span>
                        <span>
                          {stage.label}
                          {stage.percent !== null ? ` — ${stage.percent}%` : ""}
                          {stage.message && stage.key !== "completed" && (
                            <span className="stage-message mono">{stage.message}</span>
                          )}
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            )}
          </form>

          <div className="feedback">
            {error && (
              <div className="error" role="alert">
                {error}
              </div>
            )}

            {result && (
              <div className="signal-result" role="status">
                <div className="signal-result-head mono">
                  <span className="status-dot" />
                  {result.mode === "external" ? "EXTERNAL LINK REGISTERED" : "SIGNAL STORED"}
                </div>
                <div className="signal-result-body">
                  <TrackArtwork
                    url={result.track.artwork_url}
                    alt=""
                    className="artwork-result"
                  />
                  <div className="signal-result-copy">
                    <h3>{result.track.title}</h3>
                    <p>
                      {result.track.artist}
                      {result.track.album ? ` · ${result.track.album}` : ""}
                    </p>
                    <span className="mono">
                      {providerLabel(result.track.provider)}
                      {result.track.is_external
                        ? " · OFFICIAL EMBED"
                        : ` · ${formatTime(result.track.duration)}`}
                    </span>
                  </div>
                </div>
                <p className="signal-message">{result.message}</p>
                <div className="actions">
                  <button
                    type="button"
                    className="primary"
                    onClick={() => playTrack(result.track, [result.track])}
                  >
                    <IconPlay size={15} />
                    {result.mode === "external" ? "Load player" : "Play now"}
                  </button>
                  <Link className="text-link" to={`/playlists/${result.playlist_id}`}>
                    View playlist <IconArrowUpRight size={14} />
                  </Link>
                </div>
              </div>
            )}
          </div>
        </section>

        <aside className="panel protocol-panel">
          <div className="section-head">
            <div>
              <p className="eyebrow">FIELD MANUAL</p>
              <h2>Known transmissions</h2>
            </div>
          </div>
          <ul className="protocol-list">
            <li>
              <span className="protocol-icon">
                <IconImport size={17} />
              </span>
              <div>
                <strong>Direct files & open archives</strong>
                <p>
                  Any public host. The terminal reads the bytes, follows safe redirects, and
                  downloads when the source allows it. Internet Archive items need an open
                  license.
                </p>
              </div>
            </li>
            <li>
              <span className="protocol-icon">
                <IconSignalMark size={17} />
              </span>
              <div>
                <strong>Stored audio</strong>
                <p>MP3, WAV, FLAC, and OGG stay in their original form with tags and cover art.</p>
              </div>
            </li>
            <li>
              <span className="protocol-icon">
                <IconUpload size={17} />
              </span>
              <div>
                <strong>Video & convertible audio</strong>
                <p>
                  MP4, MOV, WebM, MKV, AAC, AIFF, WMA, and similar files become MP3 at 192 kbps
                  through FFmpeg.
                </p>
              </div>
            </li>
            <li>
              <span className="protocol-icon">
                <IconExternal size={17} />
              </span>
              <div>
                <strong>External networks</strong>
                <p>
                  YouTube, Vimeo, SoundCloud, and Spotify are added automatically as official
                  embeds. No audio is extracted.
                </p>
              </div>
            </li>
            <li>
              <span className="protocol-icon reject">
                <IconStop size={14} />
              </span>
              <div>
                <strong>Blocked or unreadable</strong>
                <p>
                  DRM, logins, private addresses, streaming playlists, images, PDFs, archives, and
                  MIDI files are refused with a clear reason.
                </p>
              </div>
            </li>
          </ul>
          <p className="protocol-note mono">
            DUPLICATES REUSE THE STORED SIGNAL. NO SECOND DOWNLOAD.
          </p>
        </aside>
      </div>
    </div>
  );
}
