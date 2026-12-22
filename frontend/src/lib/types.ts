type N = number | null;
export type Metadata = {
  timestamp: string;
  data_source: string;
  distance_cm: N;
  ambient_light_lux: N;
  measured_light_lux: N;
  led_brightness_percent: N;
  led_command_percent: N;
  face_brightness: N;
  left_face_brightness: N;
  right_face_brightness: N;
  brightness_difference: N;
  sharpness_score: N;
  face_count: N;
  capture_status: string;
  distance_source?: string;
  face_ratio?: N;
  filtered_light_lux?: N;
  led_target_percent?: N;
  led_pwm?: N;
  board_state?: string | null;
  replay_seconds?: N;
  highlight_percent?: N;
  shadow_percent?: N;
  fill_target?: N;
  fill_limit?: N;
  fill_source?: "face" | "lux" | null;
  fill_cutoff_lux?: N;
};
export type Entry = {
  id: number;
  record: Metadata;
  before: Metadata;
  after: Metadata | null;
};
export type Photo = { url: string; blob: Blob; entry: Entry };
export type Mode = "mock" | "hardware" | "usb" | "replay";
export const sourceLabel: Record<Mode, string> = {
  mock: "模擬模式",
  hardware: "硬體模式",
  usb: "USB 感測",
  replay: "實測回放",
};
export const usesBoardData = (mode?: string) =>
  mode === "usb" || mode === "replay";
export type State = {
  mode: Mode;
  camera: boolean;
  portrait?: {
    source: "face" | "lux";
    cutoff: number;
    full_lux: number;
    lux_target: N;
    active: boolean;
    baseline: N;
    target: number;
    limit: number;
    margin: number;
    requested: N;
    advice: string;
    clipped: boolean;
  } | null;
  dev: boolean;
  face: {
    faces?: { x: number; y: number; w: number; h: number }[];
    face_count?: number;
    face_brightness?: number;
    highlight_percent?: number;
    shadow_percent?: number;
    left_face_brightness?: number;
    right_face_brightness?: number;
    brightness_difference?: number;
    sharpness_score?: number;
    face_ratio?: number;
    pose_ok?: boolean;
    roll?: number;
  };
  sensor: {
    online: boolean;
    ambient: N;
    measured: N;
    actual: N;
    distance: N;
    ack: boolean;
    filtered_lux?: N;
    command?: N;
    target?: N;
    pwm?: N;
    port?: string | null;
    board?: "PAUSED" | "AUTO" | "FACE" | "WARMUP" | null;
    cap?: N;
    pending?: "AUTO" | "PAUSED" | "FACE" | null;
    replay_seconds?: number;
    duration?: number;
  };
  median: N;
  distance_state: string;
  light_state: string;
  level: N;
  auto: boolean;
  note: string;
  mock: { lux: number; distance: number; gain: number; fault: string } | null;
  checks: { name: string; status: string; hint: string }[];
  guide: string;
  ready: boolean;
  progress: number;
  countdown: N;
  cancelled: string;
  result?: Entry;
  received?: boolean;
  updated?: number;
};
export type Send = (msg: Record<string, unknown>) => void;
export type Sample = {
  time: string;
  t: number;
  lux: N;
  distance: N;
  filtered: N;
  led: N;
  face: N;
};
export function handoff(photo: Photo, purpose: "try-on" | "protection") {
  const body = new FormData();
  body.append("image", photo.blob, "portrait.jpg");
  body.append("metadata", JSON.stringify(photo.entry.record));
  body.append("purpose", purpose);
  return body;
}
