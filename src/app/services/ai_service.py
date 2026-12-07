from __future__ import annotations

import logging
import math
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from rehab_mtl.inference.recorder import SkeletonRecorder
    from rehab_mtl.models.shared_backbone import KeraalSharedBackbone

from app.core.config import settings
from app.core.exceptions import BadRequestError, ServiceUnavailableError

logger = logging.getLogger(__name__)

MIN_CLIP_SECONDS = 3.0
MAX_CLIP_SECONDS = 60.0
MIN_VISIBLE_RATIO = 0.7
MAX_INTERPOLATION_GAP_SECONDS = 0.5
MAX_VIDEO_SECONDS = 300.0


def supported_exercise_codes() -> set[str]:
    try:
        from rehab_mtl.datasets.label_maps import EXERCISE_TO_ID
    except ModuleNotFoundError as exc:
        raise ServiceUnavailableError("AI package is not installed.") from exc
    return set(EXERCISE_TO_ID)


def ensure_video_dependencies() -> None:
    try:
        import cv2  # noqa: F401
        import mediapipe  # noqa: F401
    except ModuleNotFoundError as exc:
        raise ServiceUnavailableError(
            "Video AI dependencies are not installed."
        ) from exc


@dataclass
class AIRuntime:
    """Giữ model đã load và error descriptions dùng chung cho toàn bộ process."""

    model_path: Path
    model: KeraalSharedBackbone | None = None
    descriptions: dict[str, Any] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def ensure_loaded(self) -> KeraalSharedBackbone:
        if self.model is not None:
            return self.model
        with self._lock:
            if self.model is not None:
                return self.model
            if not self.model_path.is_file():
                raise ServiceUnavailableError(
                    f"AI model checkpoint not found at '{self.model_path}'. "
                    "Please set AI_MODEL_PATH to an existing checkpoint file."
                )
            try:
                from rehab_mtl.inference.assessment import load_descriptions
                from rehab_mtl.inference.predictor import load_model
            except ModuleNotFoundError as exc:
                raise ServiceUnavailableError(
                    "AI dependencies are not installed."
                ) from exc
            self.model = load_model(self.model_path)
            if not self.descriptions:
                self.descriptions = load_descriptions()
            logger.info(
                "Loaded AI model from '%s' (input_dim=%s)",
                self.model_path,
                self.model.input_dim,
            )
            return self.model


def init_ai_runtime() -> AIRuntime:
    runtime = AIRuntime(model_path=settings.resolved_model_path)
    if runtime.model_path.is_file():
        runtime.ensure_loaded()
    else:
        logger.warning(
            "AI model checkpoint not found at '%s'. "
            "AI assessment endpoints will return 503 until the file is provided.",
            runtime.model_path,
        )
    return runtime


def _evaluate_recorder(
    runtime: AIRuntime,
    recorder: SkeletonRecorder,
    *,
    expected_exercise: str | None = None,
    pass_score: float | None = None,
) -> dict[str, Any]:
    """Chấm điểm một SkeletonRecorder cho 1 lần tập (dùng chung cho cả skeleton và video)."""
    model = runtime.ensure_loaded()
    import numpy as np
    from rehab_mtl.features.angles import (
        NUM_ANGLES,
        transform_kinect_sequence_to_angles,
    )
    from rehab_mtl.inference.assessment import assess
    from rehab_mtl.inference.mediapipe_to_kinect import KERAAL_FPS, KIMORE_FPS
    from rehab_mtl.inference.predictor import predict

    normalized_expected = (
        expected_exercise.strip().upper() if expected_exercise else None
    )
    total = len(recorder)
    visible_ratio = recorder.visible_frames / total if total else 0.0
    attempt: dict[str, Any] = {
        "duration_seconds": round(recorder.duration, 2),
        "visible_ratio": round(visible_ratio, 3),
    }

    if recorder.duration < MIN_CLIP_SECONDS:
        attempt["skipped"] = f"Lần tập quá ngắn (< {MIN_CLIP_SECONDS:g} giây)"
        return attempt
    if recorder.duration > MAX_CLIP_SECONDS:
        attempt["skipped"] = f"Lần tập quá dài (> {MAX_CLIP_SECONDS:g} giây)"
        return attempt
    if visible_ratio < MIN_VISIBLE_RATIO:
        attempt["skipped"] = (
            f"Chỉ thấy đủ khớp ở {visible_ratio:.0%} số frame; "
            "hãy để camera thấy toàn thân và ghi lại"
        )
        return attempt

    try:
        if model.input_dim in (NUM_ANGLES, 14, 13, 12):
            xyz = recorder.sequence_for_angles(
                max_gap_seconds=MAX_INTERPOLATION_GAP_SECONDS
            )
            xyz = xyz - xyz[0, 0].copy()
            features = transform_kinect_sequence_to_angles(xyz, target_length=90)[
                :, : model.input_dim
            ]
            if (
                features.shape != (90, model.input_dim)
                or not np.isfinite(features).all()
            ):
                raise ValueError("Chuỗi góc đầu vào không hợp lệ")
            probabilities, quality = predict(
                model, features, expected_exercise=normalized_expected
            )
        elif model.input_dim == 75:
            keraal_sequence = recorder.sequence(KERAAL_FPS)
            kimore_sequence = recorder.sequence(KIMORE_FPS)
            probabilities, quality = predict(
                model,
                keraal_sequence,
                kimore_sequence,
                expected_exercise=normalized_expected,
            )
        else:
            raise ValueError(
                f"Checkpoint có input_dim={model.input_dim}, "
                f"cần {NUM_ANGLES}, 14, 13, 12 hoặc 75"
            )
    except ValueError as exc:
        attempt["skipped"] = str(exc)
        return attempt

    conditioned = bool(
        getattr(model, "exercise_conditioned", False) and normalized_expected
    )
    result = assess(
        probabilities,
        quality if settings.AI_QUALITY_WEIGHT > 0 else None,
        expected_exercise=normalized_expected,
        exercise_mode="verify",
        conditioned=conditioned,
        pass_score=pass_score if pass_score is not None else settings.AI_PASS_SCORE,
        min_error_confidence=settings.AI_MIN_ERROR_CONFIDENCE,
        quality_weight=settings.AI_QUALITY_WEIGHT,
        scoring_mode=settings.AI_SCORING_MODE,
        descriptions=runtime.descriptions,
    )
    attempt["assessment"] = result
    return attempt


def assess_skeleton(
    runtime: AIRuntime,
    *,
    timestamps: list[float],
    landmarks: list[list[list[float]]],
    expected_exercise: str | None = None,
    pass_score: float | None = None,
) -> dict[str, Any]:
    """Chấm 1 lần tập từ chuỗi MediaPipe world landmarks [T, 33, 3|4] gửi từ client."""
    runtime.ensure_loaded()
    import numpy as np
    from rehab_mtl.inference.mediapipe_to_kinect import (
        REQUIRED_LANDMARKS,
        mediapipe_world_to_kinect,
    )
    from rehab_mtl.inference.recorder import SkeletonRecorder

    recorder = SkeletonRecorder(
        min_visibility=settings.AI_MIN_VISIBILITY,
        pitch_deg=settings.AI_CAMERA_PITCH_DEG,
    )
    required_indices = list(REQUIRED_LANDMARKS)

    for timestamp, frame_landmarks in zip(timestamps, landmarks, strict=True):
        arr = np.asarray(frame_landmarks, dtype=np.float32)
        if arr.shape[0] != 33 or arr.shape[1] not in (3, 4):
            raise BadRequestError("Each frame must have shape [33, 3] or [33, 4].")

        xyz = arr[:, :3]
        visibility = arr[:, 3] if arr.shape[1] == 4 else np.ones(33, dtype=np.float32)
        if (
            not np.isfinite(xyz).all()
            or not np.isfinite(visibility).all()
            or not (visibility[required_indices] >= settings.AI_MIN_VISIBILITY).all()
        ):
            recorder.add_frame(timestamp, None)
        else:
            kinect_frame = mediapipe_world_to_kinect(xyz, settings.AI_CAMERA_PITCH_DEG)
            recorder.add_frame(timestamp, kinect_frame)

    return _evaluate_recorder(
        runtime, recorder, expected_exercise=expected_exercise, pass_score=pass_score
    )


def _skipped_attempt(recorder: SkeletonRecorder, reason: str) -> dict[str, Any]:
    total = len(recorder)
    visible_ratio = recorder.visible_frames / total if total else 0.0
    return {
        "duration_seconds": round(recorder.duration, 2),
        "visible_ratio": round(visible_ratio, 3),
        "skipped": reason,
    }


def assess_video(
    runtime: AIRuntime,
    *,
    video_path: Path,
    expected_exercise: str | None = None,
    pass_score: float | None = None,
) -> list[dict[str, Any]]:
    runtime.ensure_loaded()
    ensure_video_dependencies()
    import cv2
    import mediapipe as mp
    from rehab_mtl.inference.attempt_detector import AutoAttemptDetector
    from rehab_mtl.inference.recorder import SkeletonRecorder, usable_kinect_frame

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise BadRequestError("Cannot open uploaded video file.")

    if hasattr(cv2, "CAP_PROP_ORIENTATION_AUTO"):
        cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
    orient_meta = int(cap.get(getattr(cv2, "CAP_PROP_ORIENTATION_META", -1)) or 0)
    orient_auto = bool(cap.get(getattr(cv2, "CAP_PROP_ORIENTATION_AUTO", -1)))
    raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    fps = raw_fps if math.isfinite(raw_fps) and raw_fps > 0 else 30.0

    def new_recorder() -> SkeletonRecorder:
        return SkeletonRecorder(
            min_visibility=settings.AI_MIN_VISIBILITY,
            pitch_deg=settings.AI_CAMERA_PITCH_DEG,
        )

    def evaluate(target: SkeletonRecorder) -> dict[str, Any]:
        return _evaluate_recorder(
            runtime,
            target,
            expected_exercise=expected_exercise,
            pass_score=pass_score,
        )

    recorder = new_recorder()
    fallback_recorder = new_recorder()
    detector = AutoAttemptDetector(
        min_attempt_seconds=MIN_CLIP_SECONDS,
        max_attempt_seconds=MAX_CLIP_SECONDS,
    )
    attempts: list[dict[str, Any]] = []
    pose = mp.solutions.pose.Pose(model_complexity=1)
    frame_index = 0

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            timestamp = frame_index / fps
            if timestamp > MAX_VIDEO_SECONDS:
                break
            frame_index += 1
            if not orient_auto and orient_meta in (90, 180, 270):
                if orient_meta == 90:
                    frame = cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
                elif orient_meta == 180:
                    frame = cv2.rotate(frame, cv2.ROTATE_180)
                elif orient_meta == 270:
                    frame = cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)

            results: Any = pose.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            kinect_frame = usable_kinect_frame(
                results,
                settings.AI_MIN_VISIBILITY,
                settings.AI_CAMERA_PITCH_DEG,
            )
            fallback_recorder.add_frame(timestamp, kinect_frame)

            was_recording = detector.state == "recording"
            event = detector.update(timestamp, kinect_frame)
            if event == "start":
                recorder.reset()
                for frame_time, stored_frame in detector.consume_pre_roll():
                    recorder.add_frame(frame_time, stored_frame)
            elif was_recording:
                recorder.add_frame(timestamp, kinect_frame)

            if event == "end":
                attempts.append(evaluate(recorder))
                recorder.reset()
            elif event == "timeout":
                attempts.append(
                    _skipped_attempt(
                        recorder, "Chưa trở về tư thế ban đầu trước thời gian tối đa"
                    )
                )
                recorder.reset()
    finally:
        cap.release()
        pose.close()

    if detector.state == "recording" and len(recorder):
        attempts.append(evaluate(recorder))
    if not attempts and len(fallback_recorder):
        attempts.append(evaluate(fallback_recorder))
    if not attempts:
        attempts.append(
            {
                "duration_seconds": 0.0,
                "visible_ratio": 0.0,
                "skipped": "Video không đọc được frame hợp lệ nào",
            }
        )
    return attempts
