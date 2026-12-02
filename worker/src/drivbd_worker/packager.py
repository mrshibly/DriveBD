"""BeamNG.drive level zip packager with 500 MB size-cap enforcement."""

from pathlib import Path
import zipfile

from drivbd_worker.config import LIMITS


class ZipSizeLimitError(ValueError):
    """Raised when the packaged zip exceeds the 500 MB cap."""


def package_level_zip(level_dir: Path, map_name: str, out_zip_path: Path) -> Path:
    """Package a BeamNG level directory into a zip rooted at levels/<map_name>/."""
    out_zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in level_dir.rglob("*"):
            if file_path.is_file():
                arcname = f"levels/{map_name}/{file_path.relative_to(level_dir).as_posix()}"
                zf.write(file_path, arcname=arcname)

    if out_zip_path.stat().st_size > LIMITS.max_zip_bytes:
        out_zip_path.unlink(missing_ok=True)
        raise ZipSizeLimitError("Packaged map exceeds 500 MB limit.")
    return out_zip_path
