import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";
import { Link } from "react-router-dom";
import {
  deleteTrack,
  getErrorMessage,
  listPlaylists,
  listTracks,
  uploadTrack,
} from "../api";
import {
  IconExternal,
  IconImport,
  IconLibrary,
  IconUpload,
} from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { TrackCard } from "../components/TrackCard";
import { canBrowserPlay } from "../format";
import { usePlayer } from "../player/PlayerContext";
import { readFavoriteIds, toggleFavoriteId } from "../preferences";
import type { PlaylistSummary, Track } from "../types";

export function LibraryPage() {
  const { playTrack, dropTrack, currentTrack, isPlaying } = usePlayer();

  const [tracks, setTracks] = useState<Track[]>([]);
  const [playlists, setPlaylists] = useState<PlaylistSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [favoriteIds, setFavoriteIds] = useState<string[]>([]);

  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploadPlaylistId, setUploadPlaylistId] = useState("");
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [trackData, playlistData] = await Promise.all([
        listTracks(),
        listPlaylists(),
      ]);
      setTracks(trackData);
      setPlaylists(playlistData);
      setLoadError(null);
      setUploadPlaylistId((previous) =>
        playlistData.some((playlist) => playlist.id === previous)
          ? previous
          : (playlistData[0]?.id ?? ""),
      );
    } catch (requestError) {
      setLoadError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setFavoriteIds(readFavoriteIds());
    void refresh();
  }, [refresh]);

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    setSelectedFile(file);
    setUploadError(null);
    setNotice(null);
    if (file) {
      const support = canBrowserPlay(file);
      if (!support.ok) {
        setUploadError(support.message ?? "This file cannot be played in this browser.");
      }
    }
  }

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (uploading) return;
    setNotice(null);
    setActionError(null);
    setUploadError(null);

    if (!selectedFile) {
      setUploadError("Choose an audio file first.");
      return;
    }
    const support = canBrowserPlay(selectedFile);
    if (!support.ok) {
      setUploadError(support.message ?? "This file cannot be played in this browser.");
      return;
    }

    const targetPlaylist = playlists.find(
      (playlist) => playlist.id === uploadPlaylistId,
    );
    setUploading(true);
    try {
      const track = await uploadTrack(selectedFile, uploadPlaylistId || undefined);
      setNotice(
        `Added "${track.title}" to your library${
          targetPlaylist ? ` and to "${targetPlaylist.name}"` : ""
        }.`,
      );
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      await refresh();
    } catch (requestError) {
      setUploadError(getErrorMessage(requestError));
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete(track: Track) {
    if (deletingId) return;
    const confirmed = window.confirm(
      `Delete "${track.title}" from your library? This also removes it from all playlists.`,
    );
    if (!confirmed) return;

    setNotice(null);
    setActionError(null);
    setDeletingId(track.id);
    try {
      await deleteTrack(track.id);
      dropTrack(track.id);
      setNotice(`Deleted "${track.title}" from your library.`);
      await refresh();
    } catch (requestError) {
      setActionError(getErrorMessage(requestError));
    } finally {
      setDeletingId(null);
    }
  }

  function handleFavorite(trackId: string) {
    setFavoriteIds(toggleFavoriteId(trackId));
  }

  const localCount = tracks.filter((track) => !track.is_external).length;

  return (
    <div>
      <div className="page-heading">
        <div>
          <p className="eyebrow">ARCHIVE // LOCAL NODE</p>
          <h1>Music Library</h1>
          <p className="lede">
            The physical collection. Every file here lives on your server, inside the green
            machine.
          </p>
        </div>
        <div className="heading-chips">
          <span className="data-chip mono">
            <span className="status-dot" /> {tracks.length} STORED
          </span>
          <span className="data-chip mono">
            <IconExternal size={12} /> {tracks.length - localCount} EMBEDS
          </span>
        </div>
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

      <section className="panel ingest-panel">
        <div className="section-head">
          <div>
            <p className="eyebrow">INGEST BAY // ACOUSTIC INPUT</p>
            <h2>Add a recording</h2>
          </div>
          <span className="data-chip mono">MAX 200 MB</span>
        </div>
        <p className="muted">
          MP3, WAV, FLAC, or OGG. Tags, duration, and embedded artwork are read automatically.
        </p>
        <form className="stack" onSubmit={handleUpload}>
          <div className="form-row upload-row">
            <div className="field grow">
              <label htmlFor="music-file">Audio file</label>
              <input
                id="music-file"
                ref={fileInputRef}
                className="file-input"
                type="file"
                accept=".mp3,.wav,.flac,.ogg,.oga,audio/mpeg,audio/wav,audio/flac,audio/ogg"
                onChange={handleFileChange}
                disabled={uploading}
              />
            </div>
            <div className="field">
              <label htmlFor="upload-playlist">Add to playlist</label>
              <select
                id="upload-playlist"
                value={uploadPlaylistId}
                onChange={(event) => setUploadPlaylistId(event.target.value)}
                disabled={uploading}
              >
                <option value="">Library only</option>
                {playlists.map((playlist) => (
                  <option key={playlist.id} value={playlist.id}>
                    {playlist.name}
                  </option>
                ))}
              </select>
            </div>
            <button type="submit" className="primary" disabled={uploading}>
              <IconUpload size={16} />
              {uploading ? "Ingesting..." : "Ingest file"}
            </button>
          </div>
          {selectedFile && (
            <p className="file-readout mono">
              READY: {selectedFile.name} · {(selectedFile.size / (1024 * 1024)).toFixed(1)} MB
            </p>
          )}
        </form>

        {(uploadError || notice) && (
          <div className="feedback">
            {uploadError && (
              <div className="error" role="alert">
                {uploadError}
              </div>
            )}
            {notice && !actionError && (
              <div className="notice" role="status">
                {notice}
              </div>
            )}
          </div>
        )}
      </section>

      <section className="panel library-panel">
        <div className="section-head">
          <div>
            <p className="eyebrow">CATALOG // ALL SIGNALS</p>
            <h2>All tracks{tracks.length > 0 ? ` (${tracks.length})` : ""}</h2>
          </div>
          <Link className="text-link" to="/import">
            Recover a link <IconImport size={14} />
          </Link>
        </div>

        {loading ? (
          <LoadingState label="Decrypting archive index..." />
        ) : loadError ? (
          <div className="error" role="alert">
            {loadError}
          </div>
        ) : tracks.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon">
              <IconLibrary size={30} />
            </span>
            <h3>No signals archived</h3>
            <p>Your music library is empty. Upload a file above, or recover music from a link.</p>
            <div className="empty-actions">
              <Link className="button-primary" to="/import">
                <IconImport size={16} /> Import a link
              </Link>
            </div>
          </div>
        ) : (
          <div className="track-grid">
            {tracks.map((track) => (
              <TrackCard
                key={track.id}
                track={track}
                isCurrent={currentTrack?.id === track.id}
                isPlaying={isPlaying}
                onPlay={(item) => playTrack(item, tracks)}
                favorite={favoriteIds.includes(track.id)}
                onToggleFavorite={handleFavorite}
                onDelete={handleDelete}
                deleting={deletingId === track.id}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
