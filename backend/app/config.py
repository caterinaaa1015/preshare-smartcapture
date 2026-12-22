"""All provisional thresholds live here. Tune them after controlled experiments."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Thresholds:
    light_dark: float = 200.0
    light_bright: float = 2000.0
    distance_near: float = 30.0
    distance_far: float = 100.0
    face_brightness_low: float = 80.0
    face_brightness_high: float = 180.0
    # Provisional camera-space values for portrait fill. Tune at the seat.
    highlight_gray: int = 245
    shadow_gray: int = 20
    max_highlight_percent: float = 3.0
    max_shadow_percent: float = 22.0
    fill_target: int = 130
    fill_margin: int = 15
    fill_limit: int = 25
    fill_step: int = 3
    fill_settle: float = 1.0
    fill_heartbeat: float = 0.45
    sensor_full_lux: int = 50
    sensor_off_lux: int = 250
    sensor_step: int = 4
    max_side_brightness_difference: float = 28.0
    min_sharpness: float = 45.0
    min_face_ratio: float = 0.045
    max_face_ratio: float = 0.45
    max_center_offset: float = 0.18
    data_stale_seconds: float = 3.0
    frame_timeout: float = 1.25
    detection_score: float = 0.78
    max_yaw_ratio: float = 0.26
    pitch_low: float = 0.29
    pitch_high: float = 0.79
    max_roll_deg: float = 17.0
    light_step: int = 10
    light_wait: float = 0.75
    light_hysteresis: float = 20.0
    max_steps: int = 12
    light_timeout: float = 14.0
    stable_seconds: float = 2.0
    simulated_led_max_lux: float = 400.0

THRESHOLDS = Thresholds()
