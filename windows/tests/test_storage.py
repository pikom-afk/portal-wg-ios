"""Тесты хранилища профилей (profiles.json) и active.conf."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from _support import key_from_seed, make_config

from portalwg import constants
from portalwg.config import PortalConfigError, PortalTunnelConfiguration
from portalwg.storage import PortalActiveConfig, PortalProfile, PortalProfileStore, PortalProfileStoreError


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="portalwg-store-")
        self.tmp = Path(self._tmp.name)
        self.store_path = self.tmp / "profiles.json"
        self.store = PortalProfileStore(self.store_path)

    def tearDown(self):
        self._tmp.cleanup()


class ProfileStoreTests(StoreTestCase):
    def test_new_store_is_empty(self):
        self.assertEqual(self.store.profiles, [])
        self.assertIsNone(self.store.selected_profile_id)
        self.assertIsNone(self.store.selected_profile)
        self.assertFalse(self.store_path.exists())

    def test_add_profile_selects_and_persists(self):
        config = make_config(amnezia=True)
        profile = self.store.add_profile("Дом", config, "warp")
        self.assertEqual(len(self.store.profiles), 1)
        self.assertEqual(self.store.selected_profile_id, profile.id)
        self.assertIs(self.store.selected_profile, profile)
        self.assertIs(self.store.profile(profile.id.lower()), profile)  # поиск без учёта регистра
        self.assertEqual(profile.name, "Дом")
        self.assertEqual(profile.source, "warp")
        self.assertEqual(profile.endpoint_summary, "162.159.192.1:2408")
        self.assertTrue(profile.is_amnezia)
        self.assertEqual(profile.peer_count, 1)
        self.assertTrue(profile.config_text.startswith("[Interface]\n"))
        self.assertEqual(profile.config_text, PortalTunnelConfiguration.parse(config).serialized())
        self.assertIsNotNone(profile.configuration)
        self.assertEqual(profile.configuration.interface.junk_packet_count, "120")
        self.assertGreaterEqual(profile.updated_at_ts, profile.created_at_ts)

        # Содержимое profiles.json: UTF-8 без экранирования кириллицы.
        raw = self.store_path.read_text(encoding="utf-8")
        self.assertIn("Дом", raw)
        data = json.loads(raw)
        self.assertEqual(data["selectedProfileID"], profile.id)
        self.assertEqual(len(data["profiles"]), 1)
        entry = data["profiles"][0]
        self.assertEqual(entry["id"], profile.id)
        self.assertEqual(entry["name"], "Дом")
        self.assertEqual(entry["source"], "warp")
        self.assertEqual(entry["configText"], profile.config_text)
        self.assertEqual(entry["endpointSummary"], "162.159.192.1:2408")
        self.assertIs(entry["isAmnezia"], True)
        self.assertEqual(entry["peerCount"], 1)
        self.assertRegex(entry["createdAt"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(entry["createdAt"], entry["updatedAt"])

    def test_source_and_name_defaults(self):
        profile = self.store.add_profile("   ", make_config(), "unknown-source")
        self.assertEqual(profile.name, "Профиль")
        self.assertEqual(profile.source, "manual")
        profile2 = self.store.add_profile("Plain", make_config(), "qr")
        self.assertEqual(profile2.source, "qr")
        self.assertFalse(profile2.is_amnezia)

    def test_unique_name(self):
        self.assertEqual(self.store.unique_name("Дом"), "Дом")
        self.assertEqual(self.store.unique_name(""), "Профиль")
        self.assertEqual(self.store.unique_name("   "), "Профиль")
        self.store.add_profile("Дом", make_config())
        self.assertEqual(self.store.unique_name("Дом"), "Дом (2)")
        self.assertEqual(self.store.unique_name("дом"), "дом (2)")  # регистронезависимо
        self.store.add_profile("Дом (2)", make_config())
        self.assertEqual(self.store.unique_name("Дом"), "Дом (3)")
        self.store.add_profile("Дом (3)", make_config())
        self.assertEqual(self.store.unique_name("Дом"), "Дом (4)")
        self.store.add_profile("Профиль", make_config())
        self.assertEqual(self.store.unique_name(""), "Профиль (2)")

    def test_add_profile_canonicalizes_text(self):
        sloppy = "\r\n".join(
            [
                "# comment",
                "[interface]",
                f"privatekey = {key_from_seed(3)}",
                "address = 10.0.0.2",
                "dns = 1.1.1.1",
                " mtu = 01420 ",
                "",
                "[peer]",
                f"publickey = {key_from_seed(9)}",
                "allowedips = 0.0.0.0/0",
                "endpoint = EXAMPLE.com:2408",
                "persistentkeepalive = 025",
                "",
            ]
        )
        profile = self.store.add_profile("Slopy", sloppy)
        self.assertIn("[Interface]\n", profile.config_text)
        self.assertNotIn("comment", profile.config_text)
        self.assertNotIn("\r", profile.config_text)
        self.assertIn("MTU = 1420", profile.config_text)
        self.assertIn("Address = 10.0.0.2/32", profile.config_text)
        self.assertIn("Endpoint = example.com:2408", profile.config_text)
        self.assertIn("PersistentKeepalive = 25", profile.config_text)
        self.assertEqual(profile.endpoint_summary, "example.com:2408")

    def test_add_profile_rejects_invalid_config(self):
        with self.assertRaises(PortalConfigError):
            self.store.add_profile("Bad", "это не конфигурация")
        with self.assertRaises(PortalConfigError):
            self.store.add_profile("Incomplete", make_config(include_peer=False))
        with self.assertRaises(PortalConfigError):
            self.store.add_profile("NoAddress", make_config(address=""))
        self.assertEqual(self.store.profiles, [])
        self.assertIsNone(self.store.selected_profile_id)
        self.assertFalse(self.store_path.exists())

    def test_update_profile_preserves_identity_and_source(self):
        first = self.store.add_profile("Первый", make_config(amnezia=True), "warp")
        second = self.store.add_profile("Второй", make_config(), "imported")
        original_created = first.created_at

        time.sleep(0.01)
        updated = self.store.update_profile(first.id, "  Новое имя  ", make_config(endpoint="203.0.113.5:51820"))
        self.assertEqual(updated.id, first.id)
        self.assertEqual(updated.name, "Новое имя")
        self.assertEqual(updated.source, "warp")
        self.assertEqual(updated.created_at, original_created)
        self.assertGreaterEqual(updated.updated_at, original_created)
        self.assertEqual(updated.endpoint_summary, "203.0.113.5:51820")
        self.assertFalse(updated.is_amnezia)
        self.assertEqual(self.store.profile(first.id), updated)
        self.assertEqual(self.store.profiles[0], updated)
        self.assertEqual(self.store.profiles[1], second)
        # Обновление не меняет выбранный профиль (выбран второй).
        self.assertEqual(self.store.selected_profile_id, second.id)

    def test_update_profile_edge_cases(self):
        profile = self.store.add_profile("Имя", make_config(), "manual")
        # Пустое имя сохраняет прежнее.
        updated = self.store.update_profile(profile.id.lower(), "   ", make_config(mtu="1400"))
        self.assertEqual(updated.name, "Имя")
        self.assertEqual(updated.config_text, PortalTunnelConfiguration.parse(make_config(mtu="1400")).serialized())

        snapshot = updated.config_text
        with self.assertRaises(PortalConfigError):
            self.store.update_profile(profile.id, "Имя", "garbage")
        self.assertEqual(self.store.profile(profile.id).config_text, snapshot)

        with self.assertRaises(PortalProfileStoreError):
            self.store.update_profile("MISSING-ID", "x", make_config())
        self.assertIsInstance(PortalProfileStoreError(), Exception)
        self.assertEqual(str(PortalProfileStoreError()), "Профиль не найден.")

    def test_select_profile(self):
        first = self.store.add_profile("A", make_config())
        second = self.store.add_profile("B", make_config())
        self.assertEqual(self.store.selected_profile_id, second.id)
        self.store.select_profile(first.id.lower())
        self.assertEqual(self.store.selected_profile_id, first.id)
        self.store.select_profile("UNKNOWN")
        self.assertEqual(self.store.selected_profile_id, first.id)
        data = json.loads(self.store_path.read_text(encoding="utf-8"))
        self.assertEqual(data["selectedProfileID"], first.id)

    def test_delete_profile_moves_selection(self):
        a = self.store.add_profile("A", make_config())
        b = self.store.add_profile("B", make_config())
        c = self.store.add_profile("C", make_config())
        self.assertEqual(self.store.selected_profile_id, c.id)

        # Удаление выбранного последнего → выбирается предыдущий.
        self.store.delete_profile(c.id)
        self.assertEqual([p.id for p in self.store.profiles], [a.id, b.id])
        self.assertEqual(self.store.selected_profile_id, b.id)

        # Удаление невыбранного не меняет выбор.
        self.store.delete_profile(a.id)
        self.assertEqual(self.store.selected_profile_id, b.id)

        # Удаление несуществующего — без изменений.
        self.store.delete_profile("NOPE")
        self.assertEqual([p.id for p in self.store.profiles], [b.id])

        # Удаление последнего → выбранного нет.
        self.store.delete_profile(b.id)
        self.assertEqual(self.store.profiles, [])
        self.assertIsNone(self.store.selected_profile_id)
        data = json.loads(self.store_path.read_text(encoding="utf-8"))
        self.assertEqual(data, {"profiles": [], "selectedProfileID": None})

    def test_delete_selected_middle_picks_next(self):
        a = self.store.add_profile("A", make_config())
        b = self.store.add_profile("B", make_config())
        c = self.store.add_profile("C", make_config())
        self.store.select_profile(b.id)
        self.store.delete_profile(b.id)
        self.assertEqual([p.id for p in self.store.profiles], [a.id, c.id])
        self.assertEqual(self.store.selected_profile_id, c.id)

    def test_reload_roundtrip(self):
        amnezia = self.store.add_profile("Amnezia", make_config(amnezia=True), "warp")
        plain = self.store.add_profile("Обычный профиль", make_config(), "qr")
        self.store.select_profile(amnezia.id)

        reloaded = PortalProfileStore(self.store_path)
        self.assertEqual([p.id for p in reloaded.profiles], [amnezia.id, plain.id])
        self.assertEqual(reloaded.selected_profile_id, amnezia.id)
        first = reloaded.profiles[0]
        self.assertEqual(first.name, "Amnezia")
        self.assertEqual(first.config_text, amnezia.config_text)
        self.assertEqual(first.source, "warp")
        self.assertTrue(first.is_amnezia)
        self.assertEqual(first.peer_count, 1)
        self.assertEqual(first.endpoint_summary, "162.159.192.1:2408")
        self.assertEqual(int(first.created_at_ts), int(amnezia.created_at_ts))
        self.assertEqual(reloaded.profiles[1].name, "Обычный профиль")
        self.assertEqual(reloaded.profiles[1].source, "qr")
        self.assertFalse(reloaded.profiles[1].is_amnezia)

    def test_corrupt_file_is_backed_up(self):
        self.store_path.write_text("{ это не json", encoding="utf-8")
        store = PortalProfileStore(self.store_path)
        self.assertEqual(store.profiles, [])
        self.assertIsNone(store.selected_profile_id)
        self.assertFalse(self.store_path.exists())
        backups = list(self.tmp.glob("profiles.corrupt-*.json"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "{ это не json")

    def test_wrong_json_structure_is_backed_up(self):
        self.store_path.write_text(json.dumps({"profiles": "oops"}), encoding="utf-8")
        store = PortalProfileStore(self.store_path)
        self.assertEqual(store.profiles, [])
        self.assertEqual(len(list(self.tmp.glob("profiles.corrupt-*.json"))), 1)

    def test_unknown_selected_id_falls_back_to_first(self):
        payload = {
            "profiles": [
                PortalProfile(name="A", config_text=make_config()).to_dict(),
                PortalProfile(name="B", config_text=make_config()).to_dict(),
            ],
            "selectedProfileID": "NO-SUCH-ID",
        }
        self.store_path.write_text(json.dumps(payload), encoding="utf-8")
        store = PortalProfileStore(self.store_path)
        self.assertEqual(len(store.profiles), 2)
        self.assertEqual(store.selected_profile_id, store.profiles[0].id)

    def test_profile_from_dict_validation_and_fallbacks(self):
        with self.assertRaises(ValueError):
            PortalProfile.from_dict({"name": "no id"})
        with self.assertRaises(ValueError):
            PortalProfile.from_dict("not a dict")  # type: ignore[arg-type]

        profile = PortalProfile.from_dict(
            {
                "id": "abc",
                "name": None,
                "configText": "garbage",
                "source": "weird",
                "createdAt": "not-a-date",
                "updatedAt": None,
            }
        )
        self.assertEqual(profile.id, "ABC")
        self.assertEqual(profile.name, "")
        self.assertEqual(profile.source, "manual")
        self.assertEqual(profile.endpoint_summary, "—")
        self.assertEqual(profile.peer_count, 0)
        self.assertFalse(profile.is_amnezia)
        self.assertIsNone(profile.configuration)

        custom = PortalProfile.from_dict(
            {
                "id": "X1",
                "name": "Имя",
                "configText": make_config(),
                "source": "imported",
                "createdAt": "2026-01-02T03:04:05Z",
                "updatedAt": "2026-01-02T03:04:06Z",
                "endpointSummary": "custom:1",
                "isAmnezia": True,
                "peerCount": 7,
            }
        )
        self.assertEqual(custom.endpoint_summary, "custom:1")
        self.assertTrue(custom.is_amnezia)
        self.assertEqual(custom.peer_count, 7)
        self.assertEqual(custom.updated_at, datetime(2026, 1, 2, 3, 4, 6, tzinfo=timezone.utc))

    def test_profile_to_dict_is_json_serializable(self):
        profile = self.store.add_profile("JSON", make_config())
        restored = PortalProfile.from_dict(json.loads(json.dumps(profile.to_dict())))
        self.assertEqual(restored.to_dict(), profile.to_dict())

    def test_default_store_path_uses_data_dir_env(self):
        old = os.environ.get("PORTALWG_DATA_DIR")
        os.environ["PORTALWG_DATA_DIR"] = str(self.tmp / "appdata")
        try:
            store = PortalProfileStore()
            self.assertEqual(store.file_path, self.tmp / "appdata" / "profiles.json")
            store.add_profile("X", make_config())
            self.assertTrue((self.tmp / "appdata" / "profiles.json").is_file())
        finally:
            if old is None:
                os.environ.pop("PORTALWG_DATA_DIR", None)
            else:
                os.environ["PORTALWG_DATA_DIR"] = old


class ActiveConfigTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="portalwg-active-")
        self._old = os.environ.get("PORTALWG_DATA_DIR")
        os.environ["PORTALWG_DATA_DIR"] = self._tmp.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("PORTALWG_DATA_DIR", None)
        else:
            os.environ["PORTALWG_DATA_DIR"] = self._old
        self._tmp.cleanup()

    def test_write_read_remove(self):
        self.assertIsNone(PortalActiveConfig.read())
        config = make_config()
        self.assertTrue(PortalActiveConfig.write(config))
        self.assertEqual(constants.active_config_file().read_text(encoding="utf-8"), config)
        self.assertEqual(PortalActiveConfig.read(), config)

        replaced = make_config(mtu="1400")
        self.assertTrue(PortalActiveConfig.write(replaced))
        self.assertEqual(PortalActiveConfig.read(), replaced)

        PortalActiveConfig.remove()
        self.assertIsNone(PortalActiveConfig.read())
        # Повторное удаление не падает.
        PortalActiveConfig.remove()
        self.assertIsNone(PortalActiveConfig.read())

    def test_blank_file_counts_as_missing(self):
        self.assertTrue(PortalActiveConfig.write("   \n"))
        self.assertIsNone(PortalActiveConfig.read())


if __name__ == "__main__":
    unittest.main()
