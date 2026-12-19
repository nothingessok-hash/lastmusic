import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
} from "react";
import { Link } from "react-router-dom";
import {
  createPlaylist,
  deletePlaylist,
  getErrorMessage,
  listPlaylists,
  renamePlaylist,
} from "../api";
import { IconPlus, IconTrash } from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { PlaylistArtwork } from "../components/PlaylistArtwork";
import { formatDate, formatTotalDuration } from "../format";
import type { PlaylistSummary } from "../types";

export function PlaylistsPage() {
  const [playlists, setPlaylists] = useState<PlaylistSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const data = await listPlaylists();
      setPlaylists(data);
      setLoadError(null);
    } catch (requestError) {
      setLoadError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setNotice(null);
    setActionError(null);
    const name = newName.trim();
    if (!name) {
      setActionError("Enter a playlist name.");
      return;
    }
    setBusy(true);
    try {
      const created = await createPlaylist(name);
      setNewName("");
      setNotice(`Created playlist "${created.name}".`);
      await refresh();
    } catch (requestError) {
      setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function handleRename(playlist: PlaylistSummary) {
    if (busy) return;
    const name = window.prompt("New playlist name:", playlist.name);
    if (name === null) return;
    if (!name.trim()) {
      setNotice(null);
      setActionError("Playlist name cannot be empty.");
      return;
    }
    setBusy(true);
    setNotice(null);
    setActionError(null);
    try {
      const updated = await renamePlaylist(playlist.id, name.trim());
      setNotice(`Renamed playlist to "${updated.name}".`);
      await refresh();
    } catch (requestError) {
      setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(playlist: PlaylistSummary) {
    if (busy) return;
    const confirmed = window.confirm(
      `Delete playlist "${playlist.name}"? The tracks stay in your music library.`,
    );
    if (!confirmed) return;
    setBusy(true);
    setNotice(null);
    setActionError(null);
    try {
      await deletePlaylist(playlist.id);
      setNotice(`Deleted playlist "${playlist.name}".`);
      await refresh();
    } catch (requestError) {
      setActionError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="page-heading">
        <div>
          <p className="eyebrow">COLLECTIONS // MEMORY NODES</p>
          <h1>Playlists</h1>
          <p className="lede">
            Collections are rooms in the archive. Shape them, reorder them, and let them hold
            both local recordings and external transmissions.
          </p>
        </div>
        <span className="data-chip mono">
          <span className="status-dot" /> {playlists.length} COLLECTIONS
        </span>
      </div>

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

      <section className="panel forge-panel">
        <div className="section-head">
          <div>
            <p className="eyebrow">FORGE // NEW COLLECTION</p>
            <h2>Create a playlist</h2>
          </div>
        </div>
        <form className="form-row" onSubmit={handleCreate}>
          <div className="field grow">
            <label htmlFor="new-playlist">Playlist name</label>
            <input
              id="new-playlist"
              type="text"
              maxLength={100}
              value={newName}
              onChange={(event) => setNewName(event.target.value)}
              placeholder="For example: Greenhouse Radio"
              disabled={busy}
            />
          </div>
          <button type="submit" className="primary" disabled={busy}>
            <IconPlus size={16} />
            {busy ? "Forging..." : "Create playlist"}
          </button>
        </form>
      </section>

      <section className="panel">
        <div className="section-head">
          <div>
            <p className="eyebrow">CATALOG // COLLECTION INDEX</p>
            <h2>Your playlists{playlists.length > 0 ? ` (${playlists.length})` : ""}</h2>
          </div>
        </div>

        {loading ? (
          <LoadingState label="Opening collection index..." />
        ) : loadError ? (
          <div className="error" role="alert">
            {loadError}
          </div>
        ) : playlists.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon">
              <IconPlus size={30} />
            </span>
            <h3>No collections yet</h3>
            <p>Create your first playlist above to start organizing the archive.</p>
          </div>
        ) : (
          <div className="playlist-grid">
            {playlists.map((playlist) => (
              <article key={playlist.id} className="playlist-card">
                <Link to={`/playlists/${playlist.id}`} className="playlist-card-main">
                  <PlaylistArtwork
                    playlistId={playlist.id}
                    name={playlist.name}
                    trackCount={playlist.track_count}
                    className="playlist-art-card"
                  />
                  <div className="playlist-card-body">
                    <p className="eyebrow">COLLECTION NODE</p>
                    <h3>{playlist.name}</h3>
                    <div className="playlist-card-meta">
                      <span className="mono">{playlist.track_count} TRACKS</span>
                      <span>{formatTotalDuration(playlist.total_duration)}</span>
                    </div>
                    <p className="mono sealed-line">SEALED {formatDate(playlist.created_at)}</p>
                  </div>
                </Link>

                <div className="playlist-card-actions">
                  <Link className="button-small" to={`/playlists/${playlist.id}`}>
                    Open
                  </Link>
                  <button
                    type="button"
                    className="button-small"
                    onClick={() => void handleRename(playlist)}
                    disabled={busy}
                  >
                    Rename
                  </button>
                  <button
                    type="button"
                    className="icon-button danger-icon"
                    onClick={() => void handleDelete(playlist)}
                    disabled={busy}
                    aria-label={`Delete playlist ${playlist.name}`}
                    title="Delete playlist"
                  >
                    <IconTrash size={15} />
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
