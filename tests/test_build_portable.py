import importlib.util
import unittest
from pathlib import Path

from uestc_energy import __version__

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_portable = _load_module("build_portable_script", REPO_ROOT / "scripts" / "build_portable.py")
release_notes = _load_module(
    "generate_release_notes_script",
    REPO_ROOT / ".github" / "scripts" / "generate_release_notes.py",
)


class BuildPortableNamingTests(unittest.TestCase):
    def test_normalize_version_tag(self):
        self.assertEqual(build_portable.normalize_version_tag("0.3.1"), "v0.3.1")
        self.assertEqual(build_portable.normalize_version_tag("v0.3.1"), "v0.3.1")
        with self.assertRaises(ValueError):
            build_portable.normalize_version_tag("   ")

    def test_default_zip_filename(self):
        self.assertEqual(
            build_portable.default_zip_filename("0.3.1"),
            "uestc-energy-v0.3.1-windows-portable.zip",
        )
        self.assertEqual(
            build_portable.default_zip_filename("v1.2.0"),
            "uestc-energy-v1.2.0-windows-portable.zip",
        )

    def test_parse_args_default_zip_uses_package_version(self):
        args = build_portable.parse_args(["--zip"], repo_root=REPO_ROOT)
        expected = REPO_ROOT / "dist-portable" / f"uestc-energy-v{__version__}-windows-portable.zip"
        self.assertEqual(args.zip_output, expected)
        self.assertEqual(args.app_version, f"v{__version__}")

    def test_parse_args_version_override(self):
        args_with_v = build_portable.parse_args(["--zip", "--version", "v0.9.0"], repo_root=REPO_ROOT)
        args_without_v = build_portable.parse_args(["--zip", "--version", "0.9.0"], repo_root=REPO_ROOT)
        expected = REPO_ROOT / "dist-portable" / "uestc-energy-v0.9.0-windows-portable.zip"
        self.assertEqual(args_with_v.zip_output, expected)
        self.assertEqual(args_without_v.zip_output, expected)

    def test_parse_args_custom_zip_path_and_no_zip(self):
        custom = build_portable.parse_args(["--zip", "custom/pkg.zip"], repo_root=REPO_ROOT)
        self.assertEqual(custom.zip_output, Path("custom/pkg.zip"))
        no_zip = build_portable.parse_args([], repo_root=REPO_ROOT)
        self.assertIsNone(no_zip.zip_output)

    def test_release_notes_includes_versioned_archive_name(self):
        notes = release_notes.render_notes(
            tag="v0.9.0",
            repository="LGD0221/uestc-energy-monitor",
            previous_tag="v0.8.0",
            commits=[],
        )
        self.assertIn("`uestc-energy-v0.9.0-windows-portable.zip`", notes)


if __name__ == "__main__":
    unittest.main()
