"""Image processing pipeline (stage 03, target selection V2-12).

Opens JPEGs, applies EXIF orientation, detects people with a duck-typed
detector, selects the target, computes the crop and saves it. Photos without
a person, with an ambiguous subject, without a valid crop, or unreadable are
copied unchanged to ``review/`` with a logged reason; originals are never
modified.
"""

from __future__ import annotations

import concurrent.futures
import inspect
import math
import pathlib
import shutil
from collections.abc import Callable

from PIL import Image, ImageOps

from app.crop import calculate_crop
from app.subject import GROUP_RATIO, select_target

_JPEG_SUFFIXES = frozenset({".jpg", ".jpeg"})
_REVIEW_LOG = "review.log"
_TRIVIAL_CROP_COVERAGE = 0.95
_BALL_PROXIMITY_FACTOR = 2.0


def default_ratio(width: int, height: int) -> tuple[int, int]:
    """Return the automatic aspect ratio: 3:2, 2:3, or 1:1 when square."""
    for value in (width, height):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"invalid dimension: {value!r}")
    if width <= 0 or height <= 0:
        raise ValueError(f"invalid dimensions: {width!r}x{height!r}")
    if width > height:
        return (3, 2)
    if height > width:
        return (2, 3)
    return (1, 1)


def _check_ratio(ratio: tuple[int, int] | None) -> None:
    if ratio is None:
        return
    if not isinstance(ratio, tuple) or len(ratio) != 2:
        raise ValueError(f"invalid ratio: {ratio!r}")
    width, height = ratio
    if isinstance(width, bool) or isinstance(height, bool):
        raise ValueError(f"invalid ratio: {ratio!r}")
    if not isinstance(width, int) or not isinstance(height, int):
        raise ValueError(f"invalid ratio: {ratio!r}")
    if width <= 0 or height <= 0:
        raise ValueError(f"invalid ratio: {ratio!r}")


def _check_margin(margin: float) -> None:
    if isinstance(margin, bool) or not isinstance(margin, (int, float)):
        raise ValueError(f"invalid margin: {margin!r}")
    if margin < 0:
        raise ValueError(f"invalid margin: {margin!r}")
    if isinstance(margin, float) and not math.isfinite(margin):
        raise ValueError(f"invalid margin: {margin!r}")


def _check_detector(detector: object) -> None:
    if not callable(getattr(detector, "detect_people", None)):
        raise ValueError(f"detector has no detect_people method: {detector!r}")


def _check_validator(validator: object | None) -> None:
    if validator is not None and not callable(
        getattr(validator, "validate_crop", None)
    ):
        raise ValueError(
            f"validator has no validate_crop method: {validator!r}")


def _format_vlm_reason(verdict: str, reason: str) -> str:
    codes = {
        "revision": "vlm_rejected",
        "incierto": "vlm_uncertain",
    }
    code = codes.get(verdict, "vlm_unavailable")
    clean = " ".join(str(reason or "").split())
    return f"{code}: {clean}" if clean else code


def _check_dir_pair(*paths: pathlib.Path) -> None:
    for path in paths:
        if not isinstance(path, pathlib.Path):
            raise ValueError(f"path must be a pathlib.Path: {path!r}")


def validate_folder_paths(input_dir: pathlib.Path, output_dir: pathlib.Path) -> None:
    """Reject a folder destination that resolves to the input folder."""
    if input_dir.resolve() == output_dir.resolve():
        raise FileExistsError(
            "input and output resolve to the same directory: "
            f"{input_dir}")


def _reject_original_destination(
    image_path: pathlib.Path, *destinations: pathlib.Path
) -> None:
    source = image_path.resolve()
    for destination in destinations:
        if destination.resolve() == source or (
            destination.exists() and destination.samefile(image_path)
        ):
            raise FileExistsError(
                f"output would overwrite original image: {image_path}")


def _reject_batch_destinations(
    entries: list[pathlib.Path],
    output_dir: pathlib.Path,
    review_dir: pathlib.Path,
    log_path: pathlib.Path,
) -> None:
    """Reject batch destinations aliasing any original before any write."""
    by_resolved: dict[pathlib.Path, pathlib.Path] = {}
    by_stat: dict[tuple[int, int], pathlib.Path] = {}
    for source in entries:
        by_resolved.setdefault(source.resolve(), source)
        try:
            stat = source.stat()
        except OSError:
            continue
        by_stat.setdefault((stat.st_dev, stat.st_ino), source)

    def check(destination: pathlib.Path) -> None:
        hit = by_resolved.get(destination.resolve())
        if hit is None:
            try:
                if destination.exists():
                    stat = destination.stat()
                    hit = by_stat.get((stat.st_dev, stat.st_ino))
            except OSError:
                hit = None
        if hit is not None:
            raise FileExistsError(
                f"output would overwrite original image: {hit}")

    for source in entries:
        check(output_dir / source.name)
        check(review_dir / source.name)
    check(log_path)


def _accepts_crop_box(validator: object | None) -> bool:
    if validator is None:
        return False
    fn = getattr(validator, "validate_crop", None)
    if not callable(fn):
        return False
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return (
        "crop_box" in params
        or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
    )


def _ball_outside_crop(
    balls: list[tuple[float, float, float, float]],
    subject: tuple[float, float, float, float],
    crop: tuple[int, int, int, int],
) -> bool:
    if not balls:
        return False
    sx = (subject[0] + subject[2]) / 2.0
    sy = (subject[1] + subject[3]) / 2.0
    max_dist = _BALL_PROXIMITY_FACTOR * max(
        subject[2] - subject[0], subject[3] - subject[1]
    )
    for bl, bt, br, bb in balls:
        if bl < crop[0] or bt < crop[1] or br > crop[2] or bb > crop[3]:
            bx = (bl + br) / 2.0
            by = (bt + bb) / 2.0
            if math.hypot(bx - sx, by - sy) <= max_dist:
                return True
    return False


def _is_trivial_crop(image: Image.Image, crop: tuple[int, int, int, int]) -> bool:
    img_area = image.width * image.height
    if img_area <= 0:
        return False
    crop_area = (crop[2] - crop[0]) * (crop[3] - crop[1])
    return (crop_area / img_area) >= _TRIVIAL_CROP_COVERAGE


def _copy_to_review(
    image_path: pathlib.Path,
    review_dir: pathlib.Path,
    copy_review: bool,
) -> None:
    if copy_review:
        shutil.copy2(image_path, review_dir / image_path.name)


def _prepare_candidate(
    image_path: pathlib.Path,
    output_dir: pathlib.Path,
    review_dir: pathlib.Path,
    detector: object,
    ratio: tuple[int, int] | None,
    margin: float,
    validator: object | None = None,
    *,
    copy_review: bool = True,
) -> tuple[str, ...]:
    """Run detection, selection, geometry and fast pre-filters on one file."""
    name = image_path.name
    try:
        with Image.open(image_path) as handle:
            image = ImageOps.exif_transpose(handle)
            if image.mode != "RGB":
                image = image.convert("RGB")
            image.load()
    except Exception:
        _copy_to_review(image_path, review_dir, copy_review)
        return ("done", "review", "unreadable",
                {"boxes": [], "subject": None, "crop": None})
    detect_scene = getattr(detector, "detect_scene", None)
    if callable(detect_scene):
        boxes, balls = detect_scene(image)
    else:
        boxes = detector.detect_people(image)  # type: ignore[union-attr]
        balls = []
    subject, reason = select_target(image, boxes)
    if reason in ("no_person", "ambiguous_subject"):
        _copy_to_review(image_path, review_dir, copy_review)
        return ("done", "review", reason,
                {"boxes": list(boxes), "subject": None, "crop": None})
    if ratio is not None:
        effective = ratio
    elif reason == "group":
        effective = GROUP_RATIO
    else:
        effective = default_ratio(*image.size)
    crop = calculate_crop(image.width, image.height, subject, effective, margin)
    if crop is None:
        _copy_to_review(image_path, review_dir, copy_review)
        return ("done", "review", "no_valid_crop",
                {"boxes": list(boxes), "subject": subject, "crop": None})
    # ponytail: small or undetected people can still be cut; improve only with
    # independently labelled, diverse events rather than guessing intent.
    subject_area = (subject[2] - subject[0]) * (subject[3] - subject[1])
    for left, top, right, bottom in boxes:
        if ((right - left) * (bottom - top) >= 0.15 * subject_area
                and left < crop[2] and right > crop[0]
                and top < crop[3] and bottom > crop[1]
                and (left < crop[0] or top < crop[1]
                     or right > crop[2] or bottom > crop[3])):
            _copy_to_review(image_path, review_dir, copy_review)
            return ("done", "review", "partial_person",
                    {"boxes": list(boxes), "subject": subject, "crop": crop})
    if _ball_outside_crop(balls, subject, crop):
        _copy_to_review(image_path, review_dir, copy_review)
        return ("done", "review", "ball_outside_crop",
                {"boxes": list(boxes), "subject": subject, "crop": crop})
    cropped = image.crop(crop)
    info = {"boxes": list(boxes), "subject": subject, "crop": crop}
    if validator is None or _is_trivial_crop(image, crop):
        destination = output_dir / name
        cropped.save(destination, format="JPEG", quality=95)
        return ("done", "saved", str(destination), info)
    return ("validate", image, cropped, crop, info)


def _validate_and_save(
    image_path: pathlib.Path,
    output_dir: pathlib.Path,
    review_dir: pathlib.Path,
    image: Image.Image,
    cropped: Image.Image,
    crop: tuple[int, int, int, int],
    info: dict,
    validator: object,
    pass_crop_box: bool,
    copy_review: bool = True,
) -> tuple[str, str, dict]:
    name = image_path.name
    try:
        if pass_crop_box:
            verdict, vlm_reason = validator.validate_crop(  # type: ignore[union-attr]
                image, cropped, crop_box=crop)
        else:
            verdict, vlm_reason = validator.validate_crop(  # type: ignore[union-attr]
                image, cropped)
    except Exception:
        verdict, vlm_reason = ("unavailable", "")
    if verdict != "aceptable":
        _copy_to_review(image_path, review_dir, copy_review)
        return ("review", _format_vlm_reason(verdict, vlm_reason), info)
    destination = output_dir / name
    cropped.save(destination, format="JPEG", quality=95)
    return ("saved", str(destination), info)


def _execute(
    image_path: pathlib.Path,
    output_dir: pathlib.Path,
    review_dir: pathlib.Path,
    detector: object,
    ratio: tuple[int, int] | None,
    margin: float,
    validator: object | None = None,
    *,
    pass_crop_box: bool | None = None,
    copy_review: bool = True,
) -> tuple[str, str, dict]:
    """Run the full pipeline for one file; return (status, detail, info)."""
    prep = _prepare_candidate(
        image_path, output_dir, review_dir, detector, ratio, margin, validator,
        copy_review=copy_review)
    if prep[0] == "done":
        return (prep[1], prep[2], prep[3])  # type: ignore[return-value]
    _tag, image, cropped, crop, info = prep
    use_box = _accepts_crop_box(validator) if pass_crop_box is None else pass_crop_box
    return _validate_and_save(
        image_path, output_dir, review_dir, image, cropped, crop, info,
        validator, use_box, copy_review=copy_review)


def _record_outcome(
    entry: pathlib.Path,
    status: str,
    detail: str,
    info: dict,
    summary: dict[str, int],
    review_by_name: dict[str, str],
    total: int,
    on_progress: Callable[[dict[str, int | str | None]], None] | None,
) -> None:
    print(f"Detected {len(info['boxes'])} person(s)")
    if info["subject"] is not None:
        print(f"Selected subject bbox: {info['subject']!r}")
    if info["crop"] is not None:
        print(f"Crop: {info['crop']!r}")
    summary["processed"] += 1
    if status == "saved":
        print(f"Saved {detail}")
        summary["saved"] += 1
    else:
        print(f"Review ({entry.name}: {detail})")
        summary["review"] += 1
        review_by_name[entry.name] = detail
    if on_progress is not None:
        on_progress({"current": entry.name, "processed": summary["processed"],
                     "total": total, "saved": summary["saved"],
                     "review": summary["review"]})


def process_image(
    image_path: pathlib.Path,
    output_dir: pathlib.Path,
    review_dir: pathlib.Path,
    detector: object,
    ratio: tuple[int, int] | None,
    margin: float,
    validator: object | None = None,
) -> tuple[str, str]:
    """Process one image; return ``("saved", path)`` or ``("review", reason)``."""
    _check_detector(detector)
    _check_validator(validator)
    _check_dir_pair(image_path, output_dir, review_dir)
    _check_ratio(ratio)
    _check_margin(margin)
    _reject_original_destination(
        image_path, output_dir / image_path.name, review_dir / image_path.name)
    output_dir.mkdir(parents=True, exist_ok=True)
    review_dir.mkdir(parents=True, exist_ok=True)
    status, detail, _info = _execute(
        image_path, output_dir, review_dir, detector, ratio, margin, validator)
    return (status, detail)


def process_folder(
    input_dir: pathlib.Path,
    output_dir: pathlib.Path,
    detector: object,
    ratio: tuple[int, int] | None,
    margin: float,
    on_progress: Callable[[dict[str, int | str | None]], None] | None = None,
    validator: object | None = None,
    *,
    copy_review: bool | None = None,
) -> dict[str, int]:
    """Process top-level JPEGs of ``input_dir``; never fail on one bad photo."""
    if on_progress is not None and not callable(on_progress):
        raise ValueError(f"on_progress must be callable: {on_progress!r}")
    _check_detector(detector)
    _check_validator(validator)
    _check_dir_pair(input_dir, output_dir)
    _check_ratio(ratio)
    _check_margin(margin)
    if not input_dir.exists():
        raise FileNotFoundError(f"input directory not found: {input_dir}")
    if not input_dir.is_dir():
        raise NotADirectoryError(f"input is not a directory: {input_dir}")
    validate_folder_paths(input_dir, output_dir)
    do_copy_review = True if copy_review is None else bool(copy_review)
    review_dir = output_dir / "review"
    log_path = output_dir / _REVIEW_LOG
    entries = sorted(input_dir.iterdir(), key=lambda p: p.name)
    batch = [entry for entry in entries
             if entry.is_file() and entry.suffix.lower() in _JPEG_SUFFIXES]
    _reject_batch_destinations(batch, output_dir, review_dir, log_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    if do_copy_review:
        review_dir.mkdir(parents=True, exist_ok=True)
    summary = {"processed": 0, "saved": 0, "review": 0, "skipped": 0}
    review_by_name: dict[str, str] = {}
    total = len(batch)
    pass_crop_box = _accepts_crop_box(validator)
    raw_workers = getattr(validator, "concurrency", 1) if validator is not None else 1
    vlm_workers = max(1, int(raw_workers)) if isinstance(raw_workers, int) and not isinstance(raw_workers, bool) else 1

    if vlm_workers == 1:
        for entry in entries:
            if entry.is_dir() or not entry.is_file():
                continue
            if entry.suffix.lower() not in _JPEG_SUFFIXES:
                print(f"Skipped {entry.name}: unsupported extension")
                summary["skipped"] += 1
                continue
            if on_progress is not None:
                on_progress({"current": entry.name, "processed": summary["processed"],
                             "total": total, "saved": summary["saved"],
                             "review": summary["review"]})
            print(f"Processing {entry.name}")
            status, detail, info = _execute(
                entry, output_dir, review_dir, detector, ratio, margin,
                validator, pass_crop_box=pass_crop_box,
                copy_review=do_copy_review)
            _record_outcome(
                entry, status, detail, info, summary, review_by_name,
                total, on_progress)
    else:
        max_in_flight = vlm_workers + 2
        pending: dict[concurrent.futures.Future, pathlib.Path] = {}

        def _drain(min_done: int) -> None:
            while len(pending) >= min_done and pending:
                done, _ = concurrent.futures.wait(
                    pending.keys(),
                    return_when=concurrent.futures.FIRST_COMPLETED,
                )
                for fut in done:
                    done_entry = pending.pop(fut)
                    status, detail, info = fut.result()
                    _record_outcome(
                        done_entry, status, detail, info, summary,
                        review_by_name, total, on_progress)

        with concurrent.futures.ThreadPoolExecutor(max_workers=vlm_workers) as pool:
            for entry in entries:
                if entry.is_dir() or not entry.is_file():
                    continue
                if entry.suffix.lower() not in _JPEG_SUFFIXES:
                    print(f"Skipped {entry.name}: unsupported extension")
                    summary["skipped"] += 1
                    continue
                if len(pending) >= max_in_flight:
                    _drain(max_in_flight)
                if on_progress is not None:
                    on_progress({"current": entry.name,
                                 "processed": summary["processed"],
                                 "total": total, "saved": summary["saved"],
                                 "review": summary["review"]})
                print(f"Processing {entry.name}")
                prep = _prepare_candidate(
                    entry, output_dir, review_dir, detector, ratio, margin,
                    validator, copy_review=do_copy_review)
                if prep[0] == "done":
                    _record_outcome(
                        entry, prep[1], prep[2], prep[3], summary,  # type: ignore[arg-type]
                        review_by_name, total, on_progress)
                else:
                    _tag, image, cropped, crop, info = prep
                    fut = pool.submit(
                        _validate_and_save,
                        entry, output_dir, review_dir, image, cropped, crop,
                        info, validator, pass_crop_box, do_copy_review,
                    )
                    pending[fut] = entry
            _drain(1)

    log_lines = [f"{name}: {review_by_name[name]}\n" for name in sorted(review_by_name)]
    (output_dir / _REVIEW_LOG).write_text("".join(log_lines), encoding="utf-8")
    return summary
