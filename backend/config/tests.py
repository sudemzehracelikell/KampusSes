import json
from unittest import mock

from django.test import SimpleTestCase

import kalite_kontrol


class SecretScanTests(SimpleTestCase):
    """NFR-13: Depoya giden dosyalarda gizli anahtar / parola taraması."""

    def test_parse_secrets_lists_file_line_and_type(self):
        output = json.dumps(
            {"results": {"config/x.py": [{"type": "Secret Keyword", "line_number": 3}]}}
        )
        self.assertEqual(kalite_kontrol.parse_secrets(output), ["config/x.py:3 (Secret Keyword)"])
        self.assertEqual(kalite_kontrol.parse_secrets(json.dumps({"results": {}})), [])

    def test_gate_fails_when_a_secret_is_found(self):
        found = json.dumps({"results": {"a.py": [{"type": "AWS Access Key", "line_number": 1}]}})
        with mock.patch.object(kalite_kontrol, "run", return_value=(0, found)), mock.patch.object(
            kalite_kontrol, "save"
        ):
            ok, detail = kalite_kontrol.check_secrets()
        self.assertFalse(ok)
        self.assertIn("1 olası", detail)

    def test_gate_fails_when_scan_cannot_run(self):
        with mock.patch.object(kalite_kontrol, "run", return_value=(1, "hata")), mock.patch.object(
            kalite_kontrol, "save"
        ):
            ok, _ = kalite_kontrol.check_secrets()
        self.assertFalse(ok)

    def test_only_generated_reports_are_excluded(self):
        import re

        pattern = re.compile(kalite_kontrol.SECRETS_EXCLUDE)
        self.assertTrue(pattern.search("backend/kalite_raporlari/5_bandit.txt"))
        self.assertTrue(pattern.search("backend\\kalite_raporlari\\5_bandit.txt"))
        self.assertFalse(pattern.search("backend/config/settings.py"))
        self.assertFalse(pattern.search("backend\\accounts\\tests.py"))  # Testler de taranır.

    def test_scan_includes_new_untracked_files(self):
        # Henüz git'e eklenmemiş ama .gitignore'da olmayan dosyalar da taranır.
        with mock.patch.object(kalite_kontrol, "run", return_value=(0, "")) as run:
            kalite_kontrol.repository_files()
        args = run.call_args.args[0]
        self.assertIn("--others", args)
        self.assertIn("--exclude-standard", args)
        self.assertIn("-z", args)

    def test_turkish_file_names_are_listed_as_is(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "ölçüm.py").write_text("x = 1\n", encoding="utf-8")
            with mock.patch.object(kalite_kontrol, "BASE_DIR", Path(root) / "backend"), mock.patch.object(
                kalite_kontrol, "run", return_value=(0, "ölçüm.py\0silinmis.py\0")
            ):
                self.assertEqual(kalite_kontrol.repository_files(), ["ölçüm.py"])

    def test_failed_scan_keeps_error_details(self):
        saved = {}
        with mock.patch.object(kalite_kontrol, "repository_files", return_value=["a.py"]), mock.patch.object(
            kalite_kontrol, "run", return_value=(2, "detect-secrets: hata ayrıntısı")
        ), mock.patch.object(kalite_kontrol, "save", side_effect=lambda name, text: saved.update({name: text})):
            ok, _ = kalite_kontrol.check_secrets()
        self.assertFalse(ok)
        self.assertIn("hata ayrıntısı", saved["7_sir_tarama.txt"])

    def test_scan_output_ignores_warnings(self):
        # Araç uyarı yazsa bile JSON çıktısı bozulmaz: yalnızca standart çıktı okunur.
        files = ["backend/a.py"]
        with mock.patch.object(kalite_kontrol, "repository_files", return_value=files), mock.patch.object(
            kalite_kontrol, "run", return_value=(0, json.dumps({"results": {}}))
        ) as run, mock.patch.object(kalite_kontrol, "save"):
            ok, _ = kalite_kontrol.check_secrets()
        self.assertTrue(ok)
        self.assertTrue(run.call_args.kwargs["stdout_only"])
        self.assertIn("backend/a.py", run.call_args.args[0])
