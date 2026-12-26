"""Тесты сетевого движка: UAPI set/get, ошибки, форматирование статистики."""

from __future__ import annotations

import base64
import unittest
from datetime import datetime

from _support import (
    PRESHARED_KEY,
    PRIVATE_KEY,
    PRIVATE_KEY_BYTES,
    PUBLIC_KEY,
    PUBLIC_KEY_BYTES,
    build_uapi_stats_text,
    key_from_seed,
    make_config,
)

from portalwg.config import PortalTunnelConfiguration
from portalwg.engine import (
    build_uapi_set_payload,
    config_to_uapi_set,
    parse_uapi_errno,
    translate_network_error,
    uapi_pipe_path,
)
from portalwg.runtime_stats import PortalFormat, PortalRuntimeStats
from portalwg.theme import format_medium_date


class UapiPipeTests(unittest.TestCase):
    def test_pipe_path(self):
        self.assertEqual(
            uapi_pipe_path(),
            r"\\.\pipe\ProtectedPrefix\Administrators\AmneziaWG\PortalWG",
        )
        self.assertEqual(
            uapi_pipe_path("Test"),
            r"\\.\pipe\ProtectedPrefix\Administrators\AmneziaWG\Test",
        )


class ConfigToUapiTests(unittest.TestCase):
    def test_full_amnezia_config(self):
        config = PortalTunnelConfiguration.parse(make_config(amnezia=True))
        lines = config_to_uapi_set(config)
        pub_hex = PUBLIC_KEY_BYTES.hex()
        # Порядок строк: приватный ключ, затем Amnezia-параметры, затем пир.
        expected = [
            "replace_peers=true",
            f"private_key={PRIVATE_KEY_BYTES.hex()}",
            "jc=120",
            "jmin=23",
            "jmax=911",
            "s1=15",
            "s2=16",
            "s3=17",
            "s4=18",
            "h1=1000001",
            "h2=1000002",
            "h3=1000003",
            "h4=1000004",
            "i1=<b 0xdeadbeef>",
            "i2=<c 0x01>",
            "i3=<d 0x02>",
            "i4=<e 0x03>",
            "i5=<f 0x04>",
            f"header_protection_key={pub_hex}",
            "content_padding_addition=10-50",
            "rekey_after_time=120",
            "rekey_timeout=5-10",
            "reject_after_time=180",
            "keepalive_timeout=10",
            "max_handshake_attempts=18",
            "random_trailers=true",
            "disable_cookies=false",
            f"public_key={PUBLIC_KEY_BYTES.hex()}",
            "endpoint=162.159.192.1:2408",
            "persistent_keepalive_interval=25",
            "replace_allowed_ips=true",
            "allowed_ip=0.0.0.0/0",
            "allowed_ip=::/0",
        ]
        self.assertEqual(lines, expected)

    def test_plain_config_has_no_amnezia_lines(self):
        config = PortalTunnelConfiguration.parse(make_config())
        lines = config_to_uapi_set(config)
        self.assertEqual(
            lines,
            [
                "replace_peers=true",
                f"private_key={PRIVATE_KEY_BYTES.hex()}",
                f"public_key={PUBLIC_KEY_BYTES.hex()}",
                "endpoint=162.159.192.1:2408",
                "persistent_keepalive_interval=25",
                "replace_allowed_ips=true",
                "allowed_ip=0.0.0.0/0",
                "allowed_ip=::/0",
            ],
        )
        for prefix in ("jc=", "jmin=", "jmax=", "s1=", "h1=", "i1=", "header_protection_key=", "random_trailers=", "rekey_after_time="):
            self.assertFalse(any(line.startswith(prefix) for line in lines), prefix)

    def test_listen_port_and_preshared_key(self):
        config = PortalTunnelConfiguration.parse(make_config(extra_interface=["ListenPort = 51820"]))
        config.peers[0].preshared_key = PRESHARED_KEY
        lines = config_to_uapi_set(config)
        self.assertEqual(lines[1], f"private_key={PRIVATE_KEY_BYTES.hex()}")
        self.assertEqual(lines[2], "listen_port=51820")
        self.assertIn(f"preshared_key={bytes(range(65, 97)).hex()}", lines)
        # preshared_key идёт сразу после public_key.
        idx = lines.index(f"public_key={PUBLIC_KEY_BYTES.hex()}")
        self.assertEqual(lines[idx + 1], f"preshared_key={bytes(range(65, 97)).hex()}")
        self.assertEqual(lines[idx + 2], "endpoint=162.159.192.1:2408")

    def test_resolved_endpoint_replaces_hostname(self):
        config = PortalTunnelConfiguration.parse(make_config(endpoint="vpn.example.com:2408"))
        lines = config_to_uapi_set(config, {0: "203.0.113.5:2408"})
        self.assertIn("endpoint=203.0.113.5:2408", lines)
        self.assertNotIn("endpoint=vpn.example.com:2408", lines)
        # Без резолва используется исходное значение.
        self.assertIn("endpoint=vpn.example.com:2408", config_to_uapi_set(config))

    def test_resolved_endpoint_for_second_peer_only(self):
        config = PortalTunnelConfiguration.parse(make_config(peer_count=2))
        config.peers[1].endpoint = "two.example.com:51820"
        lines = config_to_uapi_set(config, {1: "198.51.100.7:51820"})
        endpoints = [line for line in lines if line.startswith("endpoint=")]
        self.assertEqual(endpoints, ["endpoint=162.159.192.1:2408", "endpoint=198.51.100.7:51820"])

    def test_multiple_peers(self):
        config = PortalTunnelConfiguration.parse(make_config(peer_count=2))
        lines = config_to_uapi_set(config)
        pub2 = PortalTunnelConfiguration.parse(make_config(peer_count=2)).peers[1].public_key
        self.assertEqual(lines.count("public_key=" + PUBLIC_KEY_BYTES.hex()), 1)
        self.assertEqual(lines.count(f"public_key={pub2}"), 0)  # в UAPI — hex
        second_hex = bytes(base64.b64decode(pub2)).hex()
        self.assertEqual(lines.count(f"public_key={second_hex}"), 1)
        self.assertEqual(lines.count("replace_allowed_ips=true"), 2)
        self.assertEqual(lines.count("allowed_ip=0.0.0.0/0"), 2)
        self.assertEqual(lines.count("allowed_ip=::/0"), 2)
        self.assertEqual(lines.count("endpoint=162.159.192.1:2408"), 2)

    def test_amnezia_ranges_and_bools_are_canonical(self):
        config = PortalTunnelConfiguration.parse(
            make_config(
                extra_interface=[
                    "ContentPaddingAddition = 07-07",
                    "RekeyAfterTime = 000120",
                    "RekeyTimeout = 5 - 10",
                    "RandomTrailers = OFF",
                    "DisableCookies = yes",
                    "H1 = 00042",
                ]
            )
        )
        lines = config_to_uapi_set(config)
        self.assertIn("h1=42", lines)
        self.assertIn("content_padding_addition=7", lines)
        self.assertIn("rekey_after_time=120", lines)
        self.assertIn("rekey_timeout=5-10", lines)
        self.assertIn("random_trailers=false", lines)
        self.assertIn("disable_cookies=true", lines)

    def test_empty_optional_fields_are_omitted(self):
        text = (
            f"[Interface]\nPrivateKey = {PRIVATE_KEY}\nAddress = 172.16.0.2/32\n"
            f"[Peer]\nPublicKey = {PUBLIC_KEY}\nAllowedIPs = 10.0.0.0/8\nEndpoint = 162.159.192.1:2408\n"
        )
        config = PortalTunnelConfiguration.parse(text)
        self.assertEqual(
            config_to_uapi_set(config),
            [
                "replace_peers=true",
                f"private_key={PRIVATE_KEY_BYTES.hex()}",
                f"public_key={PUBLIC_KEY_BYTES.hex()}",
                "endpoint=162.159.192.1:2408",
                "replace_allowed_ips=true",
                "allowed_ip=10.0.0.0/8",
            ],
        )

    def test_allowed_ips_are_normalized(self):
        config = PortalTunnelConfiguration.parse(make_config(allowed_ips="10.0.0.0/8, 2001:db8:0:0::/32"))
        lines = config_to_uapi_set(config)
        self.assertIn("allowed_ip=10.0.0.0/8", lines)
        self.assertIn("allowed_ip=2001:db8::/32", lines)

    def test_special_junk_newlines_removed(self):
        config = PortalTunnelConfiguration.parse(make_config())
        config.interface.special_junk1 = "<b 0x01>\n<b 0x02>"
        lines = config_to_uapi_set(config)
        self.assertIn("i1=<b 0x01><b 0x02>", lines)

    def test_key_without_base64_padding(self):
        config = PortalTunnelConfiguration.parse(make_config())
        config.interface.private_key = PRIVATE_KEY.rstrip("=")
        lines = config_to_uapi_set(config)
        self.assertIn(f"private_key={PRIVATE_KEY_BYTES.hex()}", lines)


class UapiPayloadTests(unittest.TestCase):
    def test_build_uapi_set_payload(self):
        self.assertEqual(
            build_uapi_set_payload(["a=1", "b=2"]),
            b"set=1\na=1\nb=2\n\n",
        )
        self.assertEqual(build_uapi_set_payload([]), b"set=1\n\n\n")

    def test_parse_uapi_errno(self):
        self.assertEqual(parse_uapi_errno(b"errno=0\n\n"), 0)
        self.assertEqual(parse_uapi_errno(b"errno=-22\r\n\r\n"), -22)
        self.assertEqual(parse_uapi_errno(b"errno=-5\r\n\r\n"), -5)
        self.assertEqual(parse_uapi_errno(b"x=1\nerrno=98\n\ntrailing"), 98)
        self.assertIsNone(parse_uapi_errno(b"errno=0\n"))  # нужен пустой разделитель
        for bad in (b"", b"garbage", b"errno=abc\n\n", b"errno=-22", b"errno=-22\nmore"):
            self.assertIsNone(parse_uapi_errno(bad), bad)


class TranslateNetworkErrorTests(unittest.TestCase):
    def test_exact_codes(self):
        self.assertEqual(
            translate_network_error("ADAPTER_NOT_FOUND"),
            "Сетевой адаптер PortalWG не появился в системе. Проверьте, что движок amneziawg-go запущен с правами администратора.",
        )
        self.assertEqual(
            translate_network_error("NO_DEFAULT_ROUTE_V4"),
            "Не найден маршрут по умолчанию IPv4 для доступа к серверу VPN.",
        )
        self.assertEqual(
            translate_network_error("EMPTY_CONFIG"),
            "Внутренняя ошибка: не переданы параметры сети.",
        )

    def test_prefixed_details(self):
        self.assertEqual(
            translate_network_error("ENDPOINT_ROUTE_V4_FAILED 1.2.3.4 boom"),
            "Не удалось добавить маршрут к серверу VPN. Подробности: 1.2.3.4 boom",
        )
        self.assertEqual(
            translate_network_error("ADDRESS_V4_FAILED 172.16.0.2/32 Access denied"),
            "Не удалось назначить IP-адрес туннеля. Подробности: 172.16.0.2/32 Access denied",
        )
        self.assertEqual(
            translate_network_error("TUNNEL_ROUTE_V4_FAILED 0.0.0.0/0 err"),
            "Не удалось добавить маршрут туннеля. Подробности: 0.0.0.0/0 err",
        )

    def test_unknown_and_empty(self):
        self.assertEqual(
            translate_network_error("Some PowerShell failure"),
            "Не удалось настроить сеть туннеля: Some PowerShell failure",
        )
        self.assertEqual(
            translate_network_error("   "),
            "Не удалось настроить сеть туннеля (неизвестная ошибка).",
        )
        self.assertEqual(
            translate_network_error(""),
            "Не удалось настроить сеть туннеля (неизвестная ошибка).",
        )
        # Код с «хвостом» без пробела не считается префиксом.
        self.assertIn("ADAPTER_NOT_FOUNDX", translate_network_error("ADAPTER_NOT_FOUNDX"))


class RuntimeStatsParseTests(unittest.TestCase):
    def test_parse_two_peers_and_handshake(self):
        text = (
            f"private_key={PRIVATE_KEY_BYTES.hex()}\n"
            "listen_port=51820\n"
            f"public_key={PUBLIC_KEY_BYTES.hex()}\n"
            "endpoint=162.159.192.1:2408\n"
            "last_handshake_time_sec=1760000000\n"
            "last_handshake_time_nsec=250000000\n"
            "rx_bytes=1000\n"
            "tx_bytes=2000\n"
            "persistent_keepalive_interval=25\n"
            "\n"
            f"public_key={key_from_seed(100)}\n"
            "endpoint=203.0.113.5:51820\n"
            "last_handshake_time_sec=1760000100\n"
            "last_handshake_time_nsec=0\n"
            "rx_bytes=300\n"
            "tx_bytes=400\n"
            "persistent_keepalive_interval=15\n"
            "\n"
            "errno=0\n\n"
        )
        stats = PortalRuntimeStats.parse(text)
        self.assertEqual(stats.listen_port, 51820)
        self.assertEqual(len(stats.peers), 2)
        first, second = stats.peers
        self.assertEqual(first.public_key_hex, PUBLIC_KEY_BYTES.hex())
        self.assertEqual(first.endpoint, "162.159.192.1:2408")
        self.assertAlmostEqual(first.last_handshake, 1760000000.25)
        self.assertEqual(first.rx_bytes, 1000)
        self.assertEqual(first.tx_bytes, 2000)
        self.assertEqual(first.persistent_keepalive, "25")
        self.assertEqual(second.endpoint, "203.0.113.5:51820")
        self.assertAlmostEqual(second.last_handshake, 1760000100.0)
        self.assertEqual(second.rx_bytes, 300)
        self.assertEqual(second.tx_bytes, 400)
        self.assertEqual(second.persistent_keepalive, "15")
        self.assertEqual(stats.total_rx_bytes, 1300)
        self.assertEqual(stats.total_tx_bytes, 2400)
        self.assertAlmostEqual(stats.latest_handshake, 1760000100.0)
        self.assertIs(stats.primary_peer, second)
        self.assertFalse(stats.has_recent_handshake(now=1760000300.0))
        self.assertTrue(stats.has_recent_handshake(now=1760000280.0))
        self.assertTrue(stats.has_recent_handshake(now=1760000101.0))

    def test_latest_handshake_and_primary_peer_ignore_missing(self):
        text = (
            f"public_key={PUBLIC_KEY_BYTES.hex()}\n"
            "last_handshake_time_sec=0\n"
            "last_handshake_time_nsec=0\n"
            "rx_bytes=5\n"
            "\n"
            f"public_key={key_from_seed(100)}\n"
            "last_handshake_time_sec=1700000000\n"
            "last_handshake_time_nsec=0\n"
            "tx_bytes=7\n"
            "\n"
            f"public_key={key_from_seed(101)}\n"
            "rx_bytes=9\n"
            "\n"
        )
        stats = PortalRuntimeStats.parse(text)
        self.assertEqual(len(stats.peers), 3)
        self.assertIsNone(stats.peers[0].last_handshake)
        self.assertIsNone(stats.peers[2].last_handshake)
        self.assertEqual(stats.latest_handshake, 1700000000.0)
        self.assertIs(stats.primary_peer, stats.peers[1])
        self.assertEqual(stats.total_rx_bytes, 14)
        self.assertEqual(stats.total_tx_bytes, 7)

    def test_no_handshakes_at_all(self):
        stats = PortalRuntimeStats.parse(
            f"public_key={PUBLIC_KEY_BYTES.hex()}\nrx_bytes=1\ntx_bytes=2\n\n"
        )
        self.assertEqual(len(stats.peers), 1)
        self.assertIsNone(stats.latest_handshake)
        self.assertFalse(stats.has_recent_handshake(now=1.0))
        # primary_peer при отсутствии handshake — первый пир.
        self.assertIs(stats.primary_peer, stats.peers[0])

    def test_empty_input_and_crlf(self):
        stats = PortalRuntimeStats.parse("")
        self.assertIsNone(stats.listen_port)
        self.assertEqual(stats.peers, [])
        self.assertIsNone(stats.latest_handshake)
        self.assertEqual(stats.total_rx_bytes, 0)
        self.assertEqual(stats.total_tx_bytes, 0)
        self.assertIsNone(stats.primary_peer)
        self.assertFalse(stats.has_recent_handshake(now=1.0))

        crlf = build_uapi_stats_text(rx_bytes=10, tx_bytes=20, handshake=1700000000.5).replace("\n", "\r\n")
        stats = PortalRuntimeStats.parse(crlf)
        self.assertEqual(stats.listen_port, 51820)
        self.assertEqual(stats.total_rx_bytes, 10)
        self.assertEqual(stats.total_tx_bytes, 20)
        self.assertAlmostEqual(stats.latest_handshake, 1700000000.5)
        self.assertEqual(stats.peers[0].endpoint, "162.159.192.1:2408")

    def test_malformed_fields_do_not_crash(self):
        text = (
            "listen_port=abc\n"
            f"public_key={PUBLIC_KEY_BYTES.hex()}\n"
            "endpoint=host:1\n"
            "last_handshake_time_sec=oops\n"
            "last_handshake_time_nsec=bad\n"
            "rx_bytes=nope\n"
            "tx_bytes=nope\n"
            "some garbage line\n"
            "persistent_keepalive_interval=0\n"
            "\n"
        )
        stats = PortalRuntimeStats.parse(text)
        self.assertIsNone(stats.listen_port)
        peer = stats.peers[0]
        self.assertIsNone(peer.last_handshake)
        self.assertEqual(peer.rx_bytes, 0)
        self.assertEqual(peer.tx_bytes, 0)
        self.assertEqual(peer.persistent_keepalive, "0")
        # Ненулевые секунды без nsec дают handshake.
        stats = PortalRuntimeStats.parse(
            f"public_key={PUBLIC_KEY_BYTES.hex()}\nlast_handshake_time_sec=100\nlast_handshake_time_nsec=bad\n\n"
        )
        self.assertEqual(stats.peers[0].last_handshake, 100.0)

    def test_listen_port_after_peer_is_ignored(self):
        stats = PortalRuntimeStats.parse(f"public_key={PUBLIC_KEY_BYTES.hex()}\nlisten_port=1234\n\n")
        self.assertIsNone(stats.listen_port)


class FormatTests(unittest.TestCase):
    def test_bytes(self):
        cases = {
            0: "0 Б",
            512: "512 Б",
            1023: "1023 Б",
            1024: "1,0 КБ",
            1536: "1,5 КБ",
            1048576: "1,0 МБ",
            102400: "100 КБ",
            5 * 1024 ** 3 // 2: "2,5 ГБ",
            1024 ** 4 * 3 // 2: "1,5 ТБ",
            1024 ** 5: "1024 ТБ",
        }
        for value, expected in cases.items():
            self.assertEqual(PortalFormat.bytes(value), expected, value)

    def test_handshake_age(self):
        now = 1_800_000_000.0
        self.assertEqual(PortalFormat.handshake_age(None, now), "—")
        self.assertEqual(PortalFormat.handshake_age(0, now), "—")
        self.assertEqual(PortalFormat.handshake_age(-5, now), "—")
        self.assertEqual(PortalFormat.handshake_age(now - 0.5, now), "только что")
        self.assertEqual(PortalFormat.handshake_age(now + 100, now), "только что")
        self.assertEqual(PortalFormat.handshake_age(now - 4, now), "только что")
        self.assertEqual(PortalFormat.handshake_age(now - 30, now), "30 с назад")
        self.assertEqual(PortalFormat.handshake_age(now - 59, now), "59 с назад")
        self.assertEqual(PortalFormat.handshake_age(now - 60, now), "1 мин назад")
        self.assertEqual(PortalFormat.handshake_age(now - 150, now), "2 мин назад")
        self.assertEqual(PortalFormat.handshake_age(now - 3600, now), "1 ч назад")
        self.assertEqual(PortalFormat.handshake_age(now - 7200, now), "2 ч назад")
        self.assertEqual(PortalFormat.handshake_age(now - 86400, now), "1 дн назад")
        self.assertEqual(PortalFormat.handshake_age(now - 172800, now), "2 дн назад")

    def test_session_duration(self):
        since = 1_800_000_000.0
        self.assertEqual(PortalFormat.session_duration(None, since), "00:00")
        self.assertEqual(PortalFormat.session_duration(since, since), "00:00")
        self.assertEqual(PortalFormat.session_duration(since, since - 5), "00:00")
        self.assertEqual(PortalFormat.session_duration(since, since + 65), "01:05")
        self.assertEqual(PortalFormat.session_duration(since, since + 59), "00:59")
        self.assertEqual(PortalFormat.session_duration(since, since + 3661), "01:01:01")
        self.assertEqual(PortalFormat.session_duration(since, since + 86399), "23:59:59")
        self.assertEqual(PortalFormat.session_duration(since, since + 360000), "100:00:00")

    def test_short_key(self):
        key = "A" * 43 + "="
        self.assertEqual(PortalFormat.short_key(key), "AAAAAAAA…AAAAA=")
        self.assertEqual(PortalFormat.short_key("short"), "short")
        self.assertEqual(PortalFormat.short_key("x" * 16), "x" * 16)
        self.assertEqual(PortalFormat.short_key("x" * 17), "x" * 8 + "…" + "x" * 6)


class MediumDateTests(unittest.TestCase):
    def test_format_medium_date(self):
        months = ("янв.", "февр.", "мар.", "апр.", "мая", "июн.", "июл.", "авг.", "сент.", "окт.", "нояб.", "дек.")
        for month in range(1, 13):
            dt = datetime(2026, month, 15, 9, 5)
            expected = f"15 {months[month - 1]} 2026 г., 09:05"
            self.assertEqual(format_medium_date(dt.timestamp()), expected)
        dt = datetime(2026, 12, 26, 14, 5)
        self.assertEqual(format_medium_date(dt.timestamp()), "26 дек. 2026 г., 14:05")
        self.assertEqual(format_medium_date(float("nan")), "—")
        self.assertEqual(format_medium_date(10 ** 20), "—")


if __name__ == "__main__":
    unittest.main()
