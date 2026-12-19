export type SourceType = "upload" | "import";

export interface Track {
  id: string;
  title: string;
  artist: string;
  album: string | null;
  duration: number | null;
  source_type: SourceType;
  provider: string;
  is_external: boolean;
  audio_url: string | null;
  artwork_url: string | null;
  original_url: string | null;
  embed_url: string | null;
  embed_height: number | null;
  license_url: string | null;
  mime_type: string | null;
  file_size: number | null;
  date_added: string;
}

export interface PlaylistSummary {
  id: string;
  name: string;
  track_count: number;
  total_duration: number;
  created_at: string;
}

export interface PlaylistDetail extends PlaylistSummary {
  tracks: Track[];
}

export interface ImportResult {
  status: "imported" | "existing";
  mode: "downloaded" | "external";
  message: string;
  track: Track;
  playlist_id: string;
  added_to_playlist: boolean;
}

export interface JobStage {
  key: string;
  label: string;
  status: "active" | "done" | "failed";
  message: string | null;
  percent: number | null;
}

export interface ExternalOffer {
  provider: string;
  provider_label: string;
  title: string;
  artist: string;
  artwork_url: string | null;
  embed_url: string;
  embed_height: number | null;
  duration: number | null;
  original_url: string;
}

export type PreviewCompatibility =
  | "direct"
  | "convert_to_mp3"
  | "external_embed"
  | "unsupported";

export interface MediaPreview {
  url: string;
  source_url: string;
  final_url: string | null;
  redirected: boolean;
  provider: string;
  provider_label: string;
  source_host: string | null;
  filename: string | null;
  content_type: string | null;
  format: string | null;
  format_label: string | null;
  kind: "audio" | "video" | "page" | "unsupported" | "external";
  compatibility: PreviewCompatibility;
  compatible: boolean;
  action_label: string;
  reason: string | null;
  size_bytes: number | null;
  title: string | null;
  artist: string | null;
  album: string | null;
  duration: number | null;
  artwork_url: string | null;
  license_url: string | null;
  already_in_library: boolean;
  existing_track_id: string | null;
  external_offer: ExternalOffer | null;
}

export interface ImportJob {
  id: string;
  url: string;
  playlist_id: string;
  status: "queued" | "running" | "completed" | "failed" | "external_only";
  message: string;
  percent: number | null;
  stages: JobStage[];
  result: ImportResult | null;
  external_offer: ExternalOffer | null;
  error: string | null;
  error_code: string | null;
  created_at: string;
  updated_at: string;
}

export interface ImportJobAccepted {
  job_id: string;
  status_url: string;
}
