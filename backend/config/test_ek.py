"""Ek beyaz kutu testleri (NFR-13): gizli anahtar zorunluluğu ve DATABASE_URL ile veritabanı seçimi."""
import importlib
import os
from unittest import mock

from django.test import SimpleTestCase

from config import settings as settings_module


class SettingsBranchTests(SimpleTestCase):
    def _load(self, **env):
        keep = {k: v for k, v in os.environ.items() if k not in {"SECRET_KEY", "DEBUG", "DATABASE_URL", "DB_NAME"}}
        keep.update(env)
        with mock.patch.dict(os.environ, keep, clear=True), mock.patch("dotenv.load_dotenv"):
            return importlib.reload(settings_module)

    def tearDown(self):
        importlib.reload(settings_module)

    def test_missing_secret_key_is_fatal_in_production(self):
        with self.assertRaises(RuntimeError):
            self._load(DEBUG="False")

    def test_missing_secret_key_gets_random_key_only_in_debug(self):
        self.assertTrue(self._load(DEBUG="True").SECRET_KEY)

    def test_database_url_selects_that_database(self):
        loaded = self._load(DEBUG="False", SECRET_KEY="x", DATABASE_URL="sqlite:///ornek.sqlite3")
        self.assertIn("sqlite", loaded.DATABASES["default"]["ENGINE"])
        self.assertIn("ornek.sqlite3", str(loaded.DATABASES["default"]["NAME"]))

    def test_db_name_selects_postgres(self):
        loaded = self._load(DEBUG="False", SECRET_KEY="x", DB_NAME="kampus")
        self.assertIn("postgresql", loaded.DATABASES["default"]["ENGINE"])
        self.assertEqual(loaded.DATABASES["default"]["NAME"], "kampus")
