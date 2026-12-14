export interface User {
  id: string;
  username: string;
  active: boolean;
  role: "admin" | "operator" | "viewer";
  scope: string;
  camera_ids: string[];
  preferences: { live?: { order: string[]; page_size: number } };
}
export interface Zone {
  id: string;
  name: string;
  kind: "polygon" | "line" | "lane";
  points: number[][];
  direction: number[][];
}
export interface ModuleState {
  saved_version: number;
  applied_version: number;
  state: string;
  error: string;
}
export interface CameraState {
  gateway_error?: string;
  video?: {
    source_fps?: number;
    capture_fps?: number;
    frame_age_ms?: number;
    clients: {
      transport: string;
      delivery_fps: number;
      render_fps?: number;
      dropped_frames?: number;
      skipped_frames?: number;
      frame_age_ms?: number;
      encode_ms?: number;
      timeline_error_ms?: number;
    }[];
  };
  cadence?: {
    inference_p50_ms?: number | null;
    inference_p95_ms?: number | null;
    source_fps: number | null;
    capture_fps: number | null;
    ai_fps: number | null;
    fps_mode: string;
    skipped_frames: number;
  };
  source: string;
  error: string;
  last_frame_at?: number;
  modules: Record<string, ModuleState>;
  playback?: {
    state: string;
    position: number;
    duration: number;
    loop?: boolean;
  };
}
export interface Camera {
  id: string;
  name: string;
  area: string;
  source_kind: "rtsp" | "demo" | "file";
  video_id: string;
  file_loop: boolean;
  enabled: boolean;
  fps: number;
  priority: number;
  zones: Zone[];
  version: number;
  main_display: string;
  sub_display: string;
  has_main: boolean;
  has_sub: boolean;
  runtime: CameraState;
}
export interface SchemaProperty {
  type: string;
  title?: string;
  description?: string;
  default?: string | number;
  minimum?: number;
  maximum?: number;
  enum?: string[];
}
export interface Module {
  name: string;
  title: string;
  description: string;
  zone_kinds: string[];
  schema: { properties: Record<string, SchemaProperty> };
}
export interface Schedule {
  days: number[];
  start: string;
  end: string;
}
export interface ModuleConfig {
  module: string;
  enabled: boolean;
  test_mode: boolean;
  zone_ids: string[];
  schedule: Schedule[];
  params: Record<string, string | number>;
  version: number;
  runtime?: ModuleState;
}
export interface CameraEvent {
  id: string;
  camera_id: string;
  camera_name: string;
  module: string;
  event_type: string;
  severity: string;
  start: number;
  end: number | null;
  is_test: boolean;
  review: string;
  plate: string;
  original_plate: string;
  note: string;
  details: Record<string, unknown>;
  image_url: string | null;
  clip_status: string;
  video_url: string | null;
  clip?: { partial: boolean; seconds: number; error: string } | null;
  config_version: number;
}
export interface System {
  gateway?: {
    enabled: boolean;
    ready: boolean;
    version: string;
    error: string;
    last_failure: string;
    restarts: number;
    ports: number[];
  };
  worker_online: boolean;
  telegram_worker_online?: boolean;
  cpu_percent: number;
  gpu?: { percent: number; vram_mib: number; total_mib: number };
  memory_percent: number;
  disk_free_gb: number;
  capture_limit: number;
  benchmark?: { enabled: boolean; error: string };
  model: {
    detector_loaded: boolean;
    ocr_loaded: boolean;
    detector_configured: boolean;
    provider: string;
    error: string;
    ocr_error: string;
    last_inference_ms: number;
    details?: {
      models?: {
        file: string;
        sha256: string;
        provider: string;
        input: number[];
        dtype: string;
      }[];
      relation_method?: string;
    };
  };
  cameras: Record<string, CameraState>;
  overlays: Record<
    string,
    {
      camera_id?: string;
      timestamp: number;
      sequence: number;
      generation: number;
      source_id: string;
      position: number | null;
      simulated: boolean;
      events?: {
        id: string;
        track_id: string;
        module: string;
        zone_id: string;
      }[];
      tracks: {
        id: string;
        label: string;
        box: number[];
        plate: string;
        confidence?: number;
        attributes?: { relation?: string };
      }[];
    }
  >;
}
