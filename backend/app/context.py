"""Application context: one place that wires database, storage and services."""

from __future__ import annotations

from app.config import Settings
from app.database import Database
from app.repositories.playlists import PlaylistRepository
from app.repositories.tracks import TrackRepository
from app.services.importer.direct_audio import DirectAudioImporter
from app.services.importer.external_embed import ExternalEmbedImporter
from app.services.importer.internet_archive import InternetArchiveImporter
from app.services.importer.jobs import ImportJobManager
from app.services.importer.network import SafeHttpClient
from app.services.importer.service import ImporterRegistry, ImportService
from app.services.library import LibraryService
from app.services.media_processing import AudioProcessor
from app.services.storage import AudioStorage


class AppContext:
    def __init__(self, settings: Settings):
        self.settings = settings
        settings.ensure_directories()

        self.db = Database(settings.db_path)
        self.db.initialize()

        self.tracks = TrackRepository(self.db)
        self.playlists = PlaylistRepository(self.db)
        self.storage = AudioStorage(settings)
        self.library = LibraryService(self.storage, self.tracks)
        self.processor = AudioProcessor(self.storage)

        self.http = SafeHttpClient(
            allow_private_urls=settings.allow_private_urls,
            timeout=settings.request_timeout,
        )
        # Order matters: specific sources are checked before the direct-link fallback.
        self.registry = ImporterRegistry(
            [
                InternetArchiveImporter(
                    self.http,
                    self.storage,
                    settings.max_import_bytes,
                    timeout=settings.request_timeout,
                ),
                ExternalEmbedImporter(settings),
                DirectAudioImporter(self.http, self.storage, settings.max_import_bytes),
            ]
        )
        self.import_service = ImportService(
            self.registry, self.library, self.playlists, self.tracks, self.processor
        )
        self.jobs = ImportJobManager(self.import_service)

    def shutdown(self) -> None:
        self.jobs.shutdown()
