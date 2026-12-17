#!/usr/bin/env python3
"""Build a Windows portable bundle using official Embeddable Python + minimal launcher."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib.request import urlretrieve

DEFAULT_PYTHON_VERSION = "3.12.10"
EMBED_URL_TEMPLATE = "https://www.python.org/ftp/python/{ver}/python-{ver}-embed-amd64.zip"
AUTO_ZIP_SENTINEL = "__AUTO__"


def _read_app_version(repo_root: Path) -> str:
    init_file = repo_root / "src" / "uestc_energy" / "__init__.py"
    text = init_file.read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    if not match:
        raise ValueError(f"Unable to find __version__ in {init_file}")
    return match.group(1).strip()


def normalize_version_tag(version: str) -> str:
    cleaned = version.strip()
    if not cleaned:
        raise ValueError("Version string must not be empty")
    return cleaned if cleaned.startswith("v") else f"v{cleaned}"


def default_zip_filename(version: str) -> str:
    return f"uestc-energy-{normalize_version_tag(version)}-windows-portable.zip"


def _find_csc() -> Path:
    candidates = [
        Path(os.environ.get("WINDIR", r"C:\Windows"))
        / "Microsoft.NET"
        / "Framework64"
        / "v4.0.30319"
        / "csc.exe",
        Path(os.environ.get("WINDIR", r"C:\Windows"))
        / "Microsoft.NET"
        / "Framework"
        / "v4.0.30319"
        / "csc.exe",
    ]
    for path in candidates:
        if path.is_file():
            return path
    found = shutil.which("csc")
    if found:
        return Path(found)
    raise FileNotFoundError("Windows built-in C# compiler (csc.exe) not found")


def _download_embeddable(python_version: str, cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    archive = cache_dir / f"python-{python_version}-embed-amd64.zip"
    if archive.is_file():
        print(f"Using cached Embeddable Python: {archive}")
        return archive
    url = EMBED_URL_TEMPLATE.format(ver=python_version)
    print(f"Downloading {url} ...")
    tmp = archive.with_suffix(".zip.part")
    urlretrieve(url, tmp)
    tmp.replace(archive)
    return archive


def _configure_pth(runtime_dir: Path) -> None:
    pth_files = list(runtime_dir.glob("python*._pth"))
    if not pth_files:
        raise FileNotFoundError(f"No python*._pth file found in {runtime_dir}")
    pth_file = pth_files[0]
    zip_name = pth_file.stem + ".zip"
    content = "\n".join(
        [
            zip_name,
            ".",
            r"Lib\site-packages",
            r"..\app\src",
            "import site",
            "",
        ]
    )
    pth_file.write_text(content, encoding="utf-8")


def _install_dependencies(repo_root: Path, site_packages: Path, python_version: str) -> None:
    py_xy = ".".join(python_version.split(".")[:2])
    site_packages.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-warn-script-location",
        "--target",
        str(site_packages),
        "--platform",
        "win_amd64",
        "--only-binary=:all:",
        "--python-version",
        py_xy,
        "--implementation",
        "cp",
        "-r",
        str(repo_root / "requirements.txt"),
    ]
    print("Installing dependencies into portable runtime...")
    subprocess.run(cmd, check=True)

    # Trim bytecode caches to keep portable archive compact.
    for cache in site_packages.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)


def _copy_app(repo_root: Path, app_dir: Path) -> None:
    app_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo_root / "main.py", app_dir / "main.py")
    shutil.copytree(
        repo_root / "src" / "uestc_energy",
        app_dir / "src" / "uestc_energy",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )


def _compile_launcher(repo_root: Path, output_exe: Path) -> None:
    csc = _find_csc()
    launcher_src = repo_root / "scripts" / "launcher.cs"
    icon_path = repo_root / "src" / "uestc_energy" / "web" / "static" / "icon.ico"
    cmd = [
        str(csc),
        "/nologo",
        "/target:exe",
        "/platform:x64",
        "/optimize+",
    ]
    if icon_path.is_file():
        cmd.append(f"/win32icon:{icon_path}")
    cmd.extend([f"/out:{output_exe}", str(launcher_src)])
    print(f"Compiling launcher with {csc} ...")
    subprocess.run(cmd, check=True)


def _create_zip(bundle_dir: Path, zip_path: Path) -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for file_path in sorted(bundle_dir.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, file_path.relative_to(bundle_dir).as_posix())
    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"Created portable archive: {zip_path} ({size_mb:.2f} MB)")


def build_portable(
    repo_root: Path,
    output_dir: Path,
    cache_dir: Path,
    python_version: str,
    zip_output: Path | None = None,
) -> Path:
    embed_zip = _download_embeddable(python_version, cache_dir)

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    runtime_dir = output_dir / "runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(embed_zip, "r") as zf:
        zf.extractall(runtime_dir)

    _configure_pth(runtime_dir)
    _install_dependencies(repo_root, runtime_dir / "Lib" / "site-packages", python_version)
    _copy_app(repo_root, output_dir / "app")
    _compile_launcher(repo_root, output_dir / "uestc-energy.exe")

    if zip_output is not None:
        _create_zip(output_dir, zip_output)

    print(f"Portable bundle ready: {output_dir}")
    return output_dir


def parse_args(argv: list[str] | None = None, repo_root: Path | None = None) -> argparse.Namespace:
    root = repo_root or Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--python-version",
        default=DEFAULT_PYTHON_VERSION,
        help=f"Official Embeddable Python version (default: {DEFAULT_PYTHON_VERSION})",
    )
    parser.add_argument(
        "--version",
        dest="app_version",
        default=None,
        help="Application version for the portable archive name (default: read from __version__)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=root / "dist-portable" / "uestc-energy",
        help="Target directory for the portable bundle",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=root / "build-portable" / "cache",
        help="Cache directory for downloaded Embeddable Python archives",
    )
    parser.add_argument(
        "--zip",
        dest="zip_output",
        nargs="?",
        const=AUTO_ZIP_SENTINEL,
        default=None,
        help="Optionally create a portable .zip archive (defaults to dist-portable/uestc-energy-v<version>-windows-portable.zip)",
    )
    args = parser.parse_args(argv)
    version = args.app_version or _read_app_version(root)
    args.app_version = normalize_version_tag(version)
    if args.zip_output == AUTO_ZIP_SENTINEL:
        args.zip_output = root / "dist-portable" / default_zip_filename(args.app_version)
    elif args.zip_output is not None:
        args.zip_output = Path(args.zip_output)
    return args


def main(argv: list[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parents[1]
    args = parse_args(argv, repo_root=repo_root)
    build_portable(
        repo_root=repo_root,
        output_dir=args.output_dir.resolve(),
        cache_dir=args.cache_dir.resolve(),
        python_version=args.python_version,
        zip_output=args.zip_output.resolve() if args.zip_output else None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
