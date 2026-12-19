import { BrowserRouter, Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { Atmosphere } from "./components/Atmosphere";
import { IconHome, IconImport, IconLibrary, IconLogo, IconPlaylist } from "./components/Icons";
import { PlayerBar } from "./components/PlayerBar";
import { HomePage } from "./pages/HomePage";
import { ImportPage } from "./pages/ImportPage";
import { LibraryPage } from "./pages/LibraryPage";
import { PlaylistDetailPage } from "./pages/PlaylistDetailPage";
import { PlaylistsPage } from "./pages/PlaylistsPage";
import { PlayerProvider } from "./player/PlayerContext";

function NotFoundPage() {
  return (
    <section className="panel not-found">
      <p className="eyebrow">SIGNAL LOST // 404</p>
      <h1>No node at this coordinates</h1>
      <p className="muted">The archive does not contain this route.</p>
      <p>
        <Link className="text-link" to="/">
          Return to the terminal
        </Link>
      </p>
    </section>
  );
}

function AppShell() {
  const location = useLocation();

  return (
    <PlayerProvider>
      <div className="app">
        <Atmosphere />
        <a className="skip-link" href="#main-content">
          Skip to content
        </a>

        <header className="app-header">
          <div className="header-inner">
            <Link to="/" className="brand" aria-label="Verdant Signal home">
              <span className="brand-mark">
                <IconLogo size={26} />
              </span>
              <span className="brand-text">
                <strong>VERDANT SIGNAL</strong>
                <small className="mono">RECLAIMED AUDIO TERMINAL</small>
              </span>
            </Link>

            <div className="header-status mono" aria-hidden="true">
              <span className="status-dot" />
              NODE 07 // ONLINE
            </div>

            <nav className="nav" aria-label="Main navigation">
              <NavLink to="/" end>
                <IconHome size={16} />
                <span>Home</span>
              </NavLink>
              <NavLink to="/library">
                <IconLibrary size={16} />
                <span>Library</span>
              </NavLink>
              <NavLink to="/playlists">
                <IconPlaylist size={16} />
                <span>Playlists</span>
              </NavLink>
              <NavLink to="/import">
                <IconImport size={16} />
                <span>Import</span>
              </NavLink>
            </nav>
          </div>
        </header>

        <main className="app-main" id="main-content">
          <div className="app-content">
            <div className="page-shell" key={location.pathname}>
              <Routes>
                <Route path="/" element={<HomePage />} />
                <Route path="/library" element={<LibraryPage />} />
                <Route path="/playlists" element={<PlaylistsPage />} />
                <Route path="/playlists/:playlistId" element={<PlaylistDetailPage />} />
                <Route path="/import" element={<ImportPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Routes>
            </div>
          </div>
        </main>

        <PlayerBar />
      </div>
    </PlayerProvider>
  );
}

export default function App() {
  return (
    <BrowserRouter basename="/bio-music">
      <AppShell />
    </BrowserRouter>
  );
}
