# Copyright © 2026 Progress Software Corporation and/or its subsidiaries or affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scan import has_positional_reference, scan


class ReferenceTests(unittest.TestCase):
    def test_numeric_references(self):
        for text in ('FIND {1}.', 'MESSAGE "{2}".', "{12}", "{ 3 }", "{layout.i {2}}"):
            with self.subTest(text=text):
                self.assertTrue(has_positional_reference(text))

    def test_non_references(self):
        for text in (
            "{0}", "{&name}", "{*}", "{}",
            "/* {1} /* {2} */ {3} */", "// {2}\nMESSAGE 'ok'.",
            "~{1}", 'MESSAGE "~{2}".', "/* unmatched {2}",
        ):
            with self.subTest(text=text):
                self.assertFalse(has_positional_reference(text))

    def test_strings_and_comment_boundaries(self):
        self.assertTrue(has_positional_reference('MESSAGE "http://host/{2}".'))
        self.assertTrue(has_positional_reference('/* " */ MESSAGE "{2}".'))
        self.assertTrue(has_positional_reference('MESSAGE "/* {2} */".'))
        self.assertFalse(has_positional_reference('MESSAGE "x". /* " */ // {2}'))
        self.assertTrue(has_positional_reference('~~{2}'))


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.write("src/a.p", "MESSAGE '{2}'.")
        self.write("src/layout.w", "{1}")
        self.write("src/params.y", "{1}")
        self.write("src/params.i", "{1}")
        self.write("src/zero.p", "{0}")
        self.write("src/comment.p", "/* {2} */")
        self.write("src/skip/b.p", "{3}")
        self.write("src/other/c.p", "{4}")
        self.write("extra/d.p", "{5}")
        self.configure([
            {"type": "propath", "path": "src"},
            {"type": "source", "path": "src", "excludes": "skip/**,other/**"},
            {"type": "propath", "path": "extra"},
            {"type": "propath", "path": "${DLC}/tty"},
        ])

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def configure(self, entries):
        self.write("openedge-project.json", json.dumps({"buildPath": entries}))

    def test_scope_and_explicit_include_exception(self):
        matches, scanned, skipped, omitted = scan(self.root, [".p", ".w"], ["src/layout.w"])
        self.assertEqual(matches, ["extra/d.p", "src/a.p"])
        self.assertEqual((scanned, skipped, omitted), (4, 1, 1))

    def test_custom_extension(self):
        self.assertEqual(scan(self.root, ["y"], [])[0], ["src/params.y"])

    def test_source_includes(self):
        self.configure([{"type": "source", "path": "src", "includes": "*.p,skip/*.p"}])
        self.assertEqual(scan(self.root, [".p"], [])[0], ["src/a.p", "src/skip/b.p"])

    def test_encrypted_source_fails(self):
        (self.root / "src/a.p").write_bytes(b"\x13encrypted")
        with self.assertRaisesRegex(ValueError, "encrypted"):
            scan(self.root, [".p"], [])

    def test_invalid_configuration_fails(self):
        self.configure([{"type": "source", "path": "missing"}])
        with self.assertRaises(FileNotFoundError):
            scan(self.root, [".p"], [])

    def test_cli_output_and_failure_preserves_existing_output(self):
        script = Path(__file__).with_name("scan.py")
        command = [sys.executable, "-B", str(script), "--workspace", str(self.root)]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.root / "devops/compile-time-argument-files.txt"
        self.assertEqual(output.read_bytes(), b"extra/d.p\nsrc/a.p\nsrc/layout.w\n")
        previous = output.read_bytes()
        (self.root / "src/a.p").write_bytes(b"\0binary")
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("binary", result.stderr)
        self.assertEqual(output.read_bytes(), previous)

    def test_empty_output(self):
        command = [
            sys.executable, "-B", str(Path(__file__).with_name("scan.py")),
            "--workspace", str(self.root), "--extensions", ".cls",
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "devops/compile-time-argument-files.txt").read_bytes(), b"")


if __name__ == "__main__":
    unittest.main()
