"""Тесты разбора, валидации, нормализации и сериализации конфигураций."""

from __future__ import annotations

import unittest

from _support import (
    AMNEZIA_INTERFACE_LINES,
    PRIVATE_KEY,
    PUBLIC_KEY,
    key_from_seed,
    make_config,
    sample_private_key,
    sample_public_key,
)

from portalwg.config import (
    UINT32_MAX,
    PortalConfigError,
    PortalEndpoint,
    PortalIP,
    PortalKey,
    PortalTunnelConfiguration,
    PortalValue,
)


class ConfigErrorTests(unittest.TestCase):
    def assert_config_error(self, text: str, field, fragment: str) -> PortalConfigError:
        with self.assertRaises(PortalConfigError) as ctx:
            PortalTunnelConfiguration.parse(text)
        error = ctx.exception
        if field is None:
            self.assertIsNone(error.field, f"ожидалась структурная ошибка, получено поле {error.field!r}: {error}")
        else:
            self.assertEqual(error.field, field, str(error))
        self.assertIn(fragment, str(error))
        return error


class ParseConfigTests(ConfigErrorTests):
    def test_error_helpers(self):
        structure = PortalConfigError.structure("нет секции")
        self.assertIsNone(structure.field)
        self.assertEqual(str(structure), "нет секции")
        self.assertEqual(structure.message, "нет секции")

        field = PortalConfigError.field_error("MTU", "плохое значение")
        self.assertEqual(field.field, "MTU")
        self.assertEqual(str(field), "MTU: плохое значение")
        self.assertEqual(field.message, "плохое значение")

    def test_plain_wireguard_config(self):
        text = (
            "[Interface]\r\n"
            f"PrivateKey = {PRIVATE_KEY}\r\n"
            "Address = 172.16.0.2/32\r\n"
            "DNS = 1.1.1.1, 1.0.0.1\r\n"
            "MTU = 1420\r\n"
            "\r\n"
            "[Peer]\r\n"
            f"PublicKey = {PUBLIC_KEY}\r\n"
            "AllowedIPs = 0.0.0.0/0, ::/0\r\n"
            "Endpoint = 162.159.192.1:2408\r\n"
            "PersistentKeepalive = 25\r\n"
        )
        config = PortalTunnelConfiguration.parse(text, name="Дом")
        self.assertEqual(config.name, "Дом")
        self.assertEqual(config.interface.private_key, PRIVATE_KEY)
        self.assertEqual(config.interface.addresses, ["172.16.0.2/32"])
        self.assertEqual(config.interface.dns, ["1.1.1.1", "1.0.0.1"])
        self.assertEqual(config.interface.dns_search, [])
        self.assertEqual(config.interface.mtu, "1420")
        self.assertEqual(len(config.peers), 1)
        peer = config.peers[0]
        self.assertEqual(peer.public_key, PUBLIC_KEY)
        self.assertEqual(peer.allowed_ips, ["0.0.0.0/0", "::/0"])
        self.assertEqual(peer.endpoint, "162.159.192.1:2408")
        self.assertEqual(peer.persistent_keepalive, "25")
        self.assertEqual(config.primary_endpoint, "162.159.192.1:2408")
        self.assertFalse(config.uses_amnezia_obfuscation)
        # Сериализация не содержит AmneziaWG-полей и стабильна.
        serialized = config.serialized()
        for key in ("Jc", "Jmin", "Jmax", "S1", "H1", "I1", "HeaderProtectionKey", "RandomTrailers"):
            self.assertNotIn(f"{key} =", serialized)
        self.assertEqual(PortalTunnelConfiguration.parse(serialized).serialized(), serialized)

    def test_amneziawg_all_fields(self):
        config = PortalTunnelConfiguration.parse(make_config(amnezia=True))
        i = config.interface
        self.assertTrue(config.uses_amnezia_obfuscation)
        self.assertEqual(i.junk_packet_count, "120")
        self.assertEqual(i.junk_packet_min_size, "23")
        self.assertEqual(i.junk_packet_max_size, "911")
        self.assertEqual(i.init_packet_junk_size, "15")
        self.assertEqual(i.response_packet_junk_size, "16")
        self.assertEqual(i.cookie_reply_packet_junk_size, "17")
        self.assertEqual(i.transport_packet_junk_size, "18")
        self.assertEqual(i.init_packet_magic_header, "1000001")
        self.assertEqual(i.response_packet_magic_header, "1000002")
        self.assertEqual(i.underload_packet_magic_header, "1000003")
        self.assertEqual(i.transport_packet_magic_header, "1000004")
        self.assertEqual(i.special_junk1, "<b 0xdeadbeef>")
        self.assertEqual(i.special_junk2, "<c 0x01>")
        self.assertEqual(i.special_junk3, "<d 0x02>")
        self.assertEqual(i.special_junk4, "<e 0x03>")
        self.assertEqual(i.special_junk5, "<f 0x04>")
        self.assertEqual(i.header_protection_key, PUBLIC_KEY)
        self.assertEqual(i.content_padding_addition, "10-50")
        self.assertEqual(i.rekey_after_time, "120")
        self.assertEqual(i.rekey_timeout, "5-10")
        self.assertEqual(i.reject_after_time, "180")
        self.assertEqual(i.keepalive_timeout, "10")
        self.assertEqual(i.max_handshake_attempts, "18")
        self.assertEqual(i.random_trailers, "on")
        self.assertEqual(i.disable_cookies, "off")

        serialized = config.serialized()
        expected_prefix = [
            "[Interface]",
            f"PrivateKey = {PRIVATE_KEY}",
            "Jc = 120",
            "Jmin = 23",
            "Jmax = 911",
            "S1 = 15",
            "S2 = 16",
            "S3 = 17",
            "S4 = 18",
            "H1 = 1000001",
            "H2 = 1000002",
            "H3 = 1000003",
            "H4 = 1000004",
            "I1 = <b 0xdeadbeef>",
            "I2 = <c 0x01>",
            "I3 = <d 0x02>",
            "I4 = <e 0x03>",
            "I5 = <f 0x04>",
            f"HeaderProtectionKey = {PUBLIC_KEY}",
            "ContentPaddingAddition = 10-50",
            "RekeyAfterTime = 120",
            "RekeyTimeout = 5-10",
            "RejectAfterTime = 180",
            "KeepaliveTimeout = 10",
            "MaxHandshakeAttempts = 18",
            "RandomTrailers = on",
            "DisableCookies = off",
            "Address = 172.16.0.2/32",
            "DNS = 1.1.1.1",
            "MTU = 1280",
            "",
            "[Peer]",
            f"PublicKey = {PUBLIC_KEY}",
            "AllowedIPs = 0.0.0.0/0, ::/0",
            "Endpoint = 162.159.192.1:2408",
            "PersistentKeepalive = 25",
        ]
        self.assertEqual(serialized.split("\n"), expected_prefix + [""])
        # Повторный разбор канонического текста даёт тот же результат.
        reparsed = PortalTunnelConfiguration.parse(serialized)
        self.assertEqual(reparsed.serialized(), serialized)
        self.assertEqual(reparsed.normalized().serialized(), serialized)

    def test_normalization_of_sloppy_input(self):
        text = (
            "# комментарий целиком\n"
            "[interface] # заголовок с комментарием\n"
            f"privatekey={PRIVATE_KEY}   # ключ\r\n"
            "address = 172.16.0.2\r\n"
            "Address = fd00:0:0:0::2/128 # IPv6\r\n"
            f"DNS = 1.1.1.1, 1.0.0.1\r\n"
            "DNS = 2606:4700:4700:0:0:0:0:1111, Corp.Example.COM\r\n"
            "mtu = 01280\r\n"
            "ListenPort = 051820\r\n"
            "jc = 0120\r\n"
            "Jmin = 0\r\n"
            "Jmax = 0\r\n"
            "s1 = 0\r\n"
            "H1 = 00001\r\n"
            "H2 = 2\r\n"
            "H3 = 3\r\n"
            "H4 = 4\r\n"
            "I1 =   <b 0xCAFE>   \r\n"
            "I2 =\r\n"
            "RandomTrailers = ON\r\n"
            "DisableCookies = false\r\n"
            "ContentPaddingAddition = 7-7\r\n"
            "RekeyAfterTime = 0-0\r\n"
            "RekeyTimeout = 5 - 10\r\n"
            "\r\n"
            "[PEER]\r\n"
            f"PublicKey = {PUBLIC_KEY}\r\n"
            "AllowedIPs = 0.0.0.0/0\r\n"
            "allowedips = ::/0\r\n"
            "Endpoint = ENGAGE.CloudflareClient.com:2408 # сервер\r\n"
            "PersistentKeepalive = 025\r\n"
        )
        config = PortalTunnelConfiguration.parse(text)
        i = config.interface
        self.assertEqual(i.private_key, PRIVATE_KEY)
        self.assertEqual(i.listen_port, "51820")
        self.assertEqual(i.addresses, ["172.16.0.2/32", "fd00::2/128"])
        self.assertEqual(i.dns, ["1.1.1.1", "1.0.0.1", "2606:4700:4700::1111"])
        self.assertEqual(i.dns_search, ["Corp.Example.COM"])
        self.assertEqual(i.mtu, "1280")
        self.assertEqual(i.junk_packet_count, "120")
        self.assertEqual(i.junk_packet_min_size, "0")
        self.assertEqual(i.junk_packet_max_size, "0")
        self.assertEqual(i.init_packet_junk_size, "0")
        self.assertEqual(i.init_packet_magic_header, "1")
        self.assertEqual(i.special_junk1, "<b 0xCAFE>")
        self.assertIsNone(i.special_junk2)
        self.assertEqual(i.random_trailers, "on")
        self.assertEqual(i.disable_cookies, "off")
        self.assertEqual(i.content_padding_addition, "7")
        self.assertEqual(i.rekey_after_time, "0")
        self.assertEqual(i.rekey_timeout, "5-10")
        peer = config.peers[0]
        self.assertEqual(peer.public_key, PUBLIC_KEY)
        self.assertEqual(peer.allowed_ips, ["0.0.0.0/0", "::/0"])
        self.assertEqual(peer.endpoint, "engage.cloudflareclient.com:2408")
        self.assertEqual(peer.persistent_keepalive, "25")

        serialized = config.serialized()
        self.assertIn("DNS = 1.1.1.1, 1.0.0.1, 2606:4700:4700::1111, Corp.Example.COM", serialized)
        self.assertIn("Address = 172.16.0.2/32, fd00::2/128", serialized)
        self.assertIn("Endpoint = engage.cloudflareclient.com:2408", serialized)
        self.assertNotIn("I2 =", serialized)
        self.assertIn("ContentPaddingAddition = 7", serialized)
        self.assertIn("RekeyAfterTime = 0", serialized)
        self.assertIn("RandomTrailers = on", serialized)
        self.assertIn("DisableCookies = off", serialized)
        self.assertEqual(PortalTunnelConfiguration.parse(serialized).serialized(), serialized)

    def test_comments_and_crlf_only_file(self):
        for line_ending in ("\n", "\r\n", "\r"):
            config = PortalTunnelConfiguration.parse(make_config(line_ending=line_ending))
            self.assertEqual(config.interface.mtu, "1280")
            self.assertEqual(len(config.peers), 1)

    def test_multiple_peers(self):
        config = PortalTunnelConfiguration.parse(make_config(peer_count=2))
        self.assertEqual(len(config.peers), 2)
        self.assertEqual(config.peers[0].public_key, PUBLIC_KEY)
        self.assertEqual(config.peers[1].public_key, key_from_seed(101))
        self.assertEqual(config.primary_endpoint, "162.159.192.1:2408")
        self.assertEqual(config.serialized().count("[Peer]"), 2)

    def test_empty_optional_fields_are_ignored(self):
        text = "\n".join(
            [
                "[Interface]",
                f"PrivateKey = {PRIVATE_KEY}",
                "Address =",
                "DNS =",
                "MTU =",
                "Jc =",
                "S1 =",
                "I1 = ",
                "HeaderProtectionKey =",
                "RandomTrailers =",
                "",
                "[Peer]",
                f"PublicKey = {PUBLIC_KEY}",
                "PresharedKey =",
                "AllowedIPs =",
                "Endpoint =",
                "PersistentKeepalive =",
                "",
            ]
        )
        config = PortalTunnelConfiguration.parse(text)
        self.assertEqual(config.interface.addresses, [])
        self.assertEqual(config.interface.dns, [])
        self.assertIsNone(config.interface.mtu)
        self.assertFalse(config.uses_amnezia_obfuscation)
        self.assertEqual(config.peers[0].allowed_ips, [])
        self.assertIsNone(config.peers[0].endpoint)
        self.assertIsNone(config.primary_endpoint)
        self.assertEqual(
            config.serialized(),
            f"[Interface]\nPrivateKey = {PRIVATE_KEY}\n\n[Peer]\nPublicKey = {PUBLIC_KEY}\n",
        )

    def test_mtu_zero_and_boundaries_allowed(self):
        config = PortalTunnelConfiguration.parse(make_config(mtu="0"))
        self.assertEqual(config.interface.mtu, "0")
        config = PortalTunnelConfiguration.parse(make_config(mtu="576"))
        self.assertEqual(config.interface.mtu, "576")
        config = PortalTunnelConfiguration.parse(make_config(mtu="65535"))
        self.assertEqual(config.interface.mtu, "65535")
        max_uint = str(UINT32_MAX)
        config = PortalTunnelConfiguration.parse(
            make_config(
                extra_interface=[
                    "Jc = 128",
                    "Jmin = 1280",
                    "Jmax = 1280",
                    "S1 = 1280",
                    "S4 = 0",
                    f"H1 = {max_uint}",
                    f"H2 = {UINT32_MAX - 1}",
                    f"H3 = {UINT32_MAX - 2}",
                    f"H4 = {UINT32_MAX - 3}",
                    "ListenPort = 65535",
                ],
            )
        )
        self.assertEqual(config.interface.junk_packet_count, "128")
        self.assertEqual(config.interface.init_packet_magic_header, max_uint)
        self.assertEqual(config.interface.listen_port, "65535")

    def test_uses_amnezia_obfuscation_detects_each_group(self):
        baseline = make_config()
        self.assertFalse(PortalTunnelConfiguration.parse(baseline).uses_amnezia_obfuscation)
        for extra in (
            ["Jc = 3"],
            ["Jmin = 10"],
            ["Jmax = 10"],
            ["S1 = 5"],
            ["S4 = 5"],
            ["H1 = 5"],
            ["H4 = 5"],
            ["I5 = <x>"],
            [f"HeaderProtectionKey = {PUBLIC_KEY}"],
        ):
            config = PortalTunnelConfiguration.parse(make_config(extra_interface=extra))
            self.assertTrue(config.uses_amnezia_obfuscation, extra)
        # Timings и флаги AmneziaWG 3 сами по себе не включают обфускацию.
        config = PortalTunnelConfiguration.parse(
            make_config(
                extra_interface=[
                    "ContentPaddingAddition = 10",
                    "RekeyAfterTime = 120",
                    "RejectAfterTime = 180",
                    "RandomTrailers = on",
                    "DisableCookies = on",
                ]
            )
        )
        self.assertFalse(config.uses_amnezia_obfuscation)


class ConfigValidationErrorTests(ConfigErrorTests):
    def test_missing_interface_section(self):
        self.assert_config_error("", None, "отсутствует секция [Interface]")
        self.assert_config_error("[Peer]\nPublicKey = " + PUBLIC_KEY, None, "отсутствует секция [Interface]")

    def test_parameter_outside_section(self):
        self.assert_config_error(f"PrivateKey = {PRIVATE_KEY}", None, "должен находиться внутри секции")

    def test_unknown_section(self):
        self.assert_config_error(
            f"[Interface]\nPrivateKey = {PRIVATE_KEY}\n[Foo]\nBar = 1\n", None, "неизвестная секция «[Foo]»"
        )

    def test_multiple_interface_sections(self):
        text = f"[Interface]\nPrivateKey = {PRIVATE_KEY}\n[Peer]\nPublicKey = {PUBLIC_KEY}\n[Interface]\nMTU = 1280\n"
        self.assert_config_error(text, None, "уже была объявлена выше")

    def test_duplicate_scalar_key(self):
        text = f"[Interface]\nPrivateKey = {PRIVATE_KEY}\nMTU = 1280\nMTU = 1400\n"
        self.assert_config_error(text, None, "уже задан")

    def test_line_without_equals(self):
        self.assert_config_error(f"[Interface]\nPrivateKey = {PRIVATE_KEY}\nпросто текст\n", None, "не удалось разобрать")

    def test_empty_key(self):
        self.assert_config_error(f"[Interface]\n= {PRIVATE_KEY}\n", None, "пустое имя параметра")

    def test_unknown_interface_key(self):
        self.assert_config_error(f"[Interface]\nPrivateKey = {PRIVATE_KEY}\nFoo = bar\n", None, "неизвестный параметр «Foo»")

    def test_unknown_peer_key(self):
        text = f"[Interface]\nPrivateKey = {PRIVATE_KEY}\n[Peer]\nPublicKey = {PUBLIC_KEY}\nBogus = 1\n"
        self.assert_config_error(text, None, "неизвестный параметр «Bogus»")

    def test_missing_and_invalid_private_key(self):
        self.assert_config_error("[Interface]\nMTU = 1280\n", "PrivateKey", "не задан приватный ключ")
        self.assert_config_error("[Interface]\nPrivateKey = not-a-key\n", "PrivateKey", "некорректный ключ")

    def test_invalid_listen_port(self):
        self.assert_config_error(make_config(extra_interface=["ListenPort = 65536"]), "ListenPort", "от 0 до 65535")
        self.assert_config_error(make_config(extra_interface=["ListenPort = -1"]), "ListenPort", "от 0 до 65535")

    def test_invalid_address(self):
        for address in ("172.16.0.2/33", "not-an-ip", "fd00::1/129", "172.16.0.2/abc", "10.0.0.1/32/8"):
            self.assert_config_error(make_config(address=address), "Address", "не является IP-адресом или CIDR")

    def test_invalid_dns(self):
        self.assert_config_error(make_config(dns="bad$domain"), "DNS", "доменом поиска")
        self.assert_config_error(make_config(dns="example..com"), "DNS", "доменом поиска")
        self.assert_config_error(make_config(dns="1.1.1.1, домен.рф"), "DNS", "доменом поиска")

    def test_invalid_mtu(self):
        for mtu in ("575", "65536", "-1", "abc", "1280.5"):
            self.assert_config_error(make_config(mtu=mtu), "MTU", "от 576 до 65535")

    def test_invalid_junk_packet_parameters(self):
        self.assert_config_error(make_config(extra_interface=["Jc = 129"]), "Jc", "от 0 до 128")
        self.assert_config_error(make_config(extra_interface=["Jc = x"]), "Jc", "от 0 до 128")
        self.assert_config_error(make_config(extra_interface=["Jmin = 1281"]), "Jmin", "от 0 до 1280")
        self.assert_config_error(make_config(extra_interface=["Jmax = -2"]), "Jmax", "от 0 до 1280")
        self.assert_config_error(make_config(extra_interface=["S1 = 1281"]), "S1", "от 0 до 1280")
        self.assert_config_error(make_config(extra_interface=["S2 = 2000"]), "S2", "от 0 до 1280")
        self.assert_config_error(make_config(extra_interface=["S3 = bad"]), "S3", "от 0 до 1280")
        self.assert_config_error(make_config(extra_interface=["S4 = 1281"]), "S4", "от 0 до 1280")

    def test_jmin_greater_than_jmax(self):
        self.assert_config_error(make_config(extra_interface=["Jmin = 100", "Jmax = 50"]), "Jmin / Jmax", "не может быть больше Jmax")

    def test_magic_headers_validation(self):
        self.assert_config_error(
            make_config(extra_interface=["H1 = 1000001", "H2 = 1000001"]), "H2", "уже используется параметром H1"
        )
        self.assert_config_error(
            make_config(extra_interface=["H3 = 1000003", "H4 = 1000003"]), "H4", "уже используется параметром H3"
        )
        self.assert_config_error(
            make_config(extra_interface=[f"H1 = {UINT32_MAX + 1}"]), "H1", "от 0 до 4294967295"
        )
        self.assert_config_error(make_config(extra_interface=["H3 = -5"]), "H3", "от 0 до 4294967295")

    def test_special_junk_validation(self):
        self.assert_config_error(
            make_config(extra_interface=["I1 = " + "x" * 4097]), "I1", "слишком длинное значение"
        )

    def test_header_protection_key_validation(self):
        self.assert_config_error(
            make_config(extra_interface=["HeaderProtectionKey = broken"]),
            "HeaderProtectionKey",
            "некорректный ключ",
        )

    def test_timings_and_flags_validation(self):
        for key in (
            "ContentPaddingAddition",
            "RekeyAfterTime",
            "RekeyTimeout",
            "RejectAfterTime",
            "KeepaliveTimeout",
            "MaxHandshakeAttempts",
        ):
            self.assert_config_error(make_config(extra_interface=[f"{key} = abc"]), key, "ожидается число или диапазон")
            self.assert_config_error(make_config(extra_interface=[f"{key} = 50-10"]), key, "ожидается число или диапазон")
            self.assert_config_error(
                make_config(extra_interface=[f"{key} = {UINT32_MAX + 1}"]), key, "ожидается число или диапазон"
            )
        for key in ("RandomTrailers", "DisableCookies"):
            self.assert_config_error(make_config(extra_interface=[f"{key} = maybe"]), key, "ожидается on/off")

    def test_peer_validation(self):
        self.assert_config_error(
            f"[Interface]\nPrivateKey = {PRIVATE_KEY}\n[Peer]\nAllowedIPs = 0.0.0.0/0\n",
            "PublicKey (пир 1)",
            "не задан публичный ключ",
        )
        self.assert_config_error(
            f"[Interface]\nPrivateKey = {PRIVATE_KEY}\n[Peer]\nPublicKey = broken\n",
            "PublicKey (пир 1)",
            "некорректный ключ",
        )
        self.assert_config_error(
            make_config(extra_peer=["PresharedKey = broken"]), "PresharedKey (пир 1)", "некорректный ключ"
        )
        self.assert_config_error(make_config(allowed_ips="banana"), "AllowedIPs (пир 1)", "не является IP-адресом или CIDR")
        self.assert_config_error(make_config(endpoint="vpn.example.com"), "Endpoint (пир 1)", "host:port")
        self.assert_config_error(make_config(endpoint="host:99999"), "Endpoint (пир 1)", "host:port")
        self.assert_config_error(make_config(keepalive="65536"), "PersistentKeepalive (пир 1)", "от 0 до 65535")
        self.assert_config_error(make_config(keepalive="25-10"), "PersistentKeepalive (пир 1)", "от 0 до 65535")

    def test_duplicate_peer_public_keys(self):
        text = (
            f"[Interface]\nPrivateKey = {PRIVATE_KEY}\n"
            f"[Peer]\nPublicKey = {PUBLIC_KEY}\nAllowedIPs = 0.0.0.0/0\nEndpoint = 162.159.192.1:2408\n"
            f"[Peer]\nPublicKey = {PUBLIC_KEY}\nAllowedIPs = 0.0.0.0/0\nEndpoint = 162.159.192.2:2408\n"
        )
        self.assert_config_error(text, "PublicKey (пир 2)", "уже используется пиром 1")

    def test_second_peer_reports_its_number(self):
        text = make_config(peer_count=1) + (
            f"\n[Peer]\nPublicKey = {key_from_seed(77)}\nAllowedIPs = 10.0.0.0/8\n"
            "Endpoint = vpn.example.com:2408\nwrong-line\n"
        )
        error = self.assert_config_error(text, None, "не удалось разобрать")
        self.assertIn("Строка", str(error))

    def test_second_peer_semantic_error_reports_its_number(self):
        text = make_config(peer_count=1) + (
            f"\n[Peer]\nPublicKey = {key_from_seed(77)}\nAllowedIPs = banana\nEndpoint = 162.159.192.2:2408\n"
        )
        self.assert_config_error(text, "AllowedIPs (пир 2)", "не является IP-адресом или CIDR")


class ValidateForUseTests(ConfigErrorTests):
    def test_parse_accepts_incomplete_but_use_requires_them(self):
        config = PortalTunnelConfiguration.parse(f"[Interface]\nPrivateKey = {PRIVATE_KEY}\n")
        with self.assertRaises(PortalConfigError) as ctx:
            config.validate_for_use()
        self.assertEqual(ctx.exception.field, "Address")

        config = PortalTunnelConfiguration.parse(make_config(address=""))
        with self.assertRaises(PortalConfigError) as ctx:
            config.validate_for_use()
        self.assertEqual(ctx.exception.field, "Address")

        config = PortalTunnelConfiguration.parse(make_config(include_peer=False))
        with self.assertRaises(PortalConfigError) as ctx:
            config.validate_for_use()
        self.assertEqual(ctx.exception.field, "Peer")

        config = PortalTunnelConfiguration.parse(make_config(allowed_ips=""))
        with self.assertRaises(PortalConfigError) as ctx:
            config.validate_for_use()
        self.assertEqual(ctx.exception.field, "AllowedIPs (пир 1)")

        config = PortalTunnelConfiguration.parse(make_config(endpoint=""))
        with self.assertRaises(PortalConfigError) as ctx:
            config.validate_for_use()
        self.assertEqual(ctx.exception.field, "Endpoint (пир 1)")

    def test_complete_config_passes(self):
        PortalTunnelConfiguration.parse(make_config(amnezia=True)).validate_for_use()
        PortalTunnelConfiguration.parse(make_config(amnezia=True, peer_count=3)).validate_for_use()

    def test_programmatic_dns_server_must_be_ip(self):
        config = PortalTunnelConfiguration.parse(make_config())
        config.interface.dns = ["999.1.1.1"]
        with self.assertRaises(PortalConfigError) as ctx:
            config.validate()
        self.assertEqual(ctx.exception.field, "DNS")
        self.assertIn("не является IP-адресом", str(ctx.exception))


class PrimitiveParsingTests(unittest.TestCase):
    def test_endpoint_canonical(self):
        cases = {
            "162.159.192.1:2408": "162.159.192.1:2408",
            "  162.159.192.1:2408  ": "162.159.192.1:2408",
            "Example.COM:2408": "example.com:2408",
            "vpn.example.com:51820": "vpn.example.com:51820",
            "1.2.3.4:65535": "1.2.3.4:65535",
            "1.2.3.4:1": "1.2.3.4:1",
            "[2606:4700:4700::1111]:2408": "[2606:4700:4700::1111]:2408",
            "[2606:4700:4700:0:0:0:0:1111]:2408": "[2606:4700:4700::1111]:2408",
            "engage.cloudflareclient.com:2408": "engage.cloudflareclient.com:2408",
        }
        for raw, expected in cases.items():
            self.assertEqual(PortalEndpoint.canonical(raw), expected, raw)

        invalid = [
            "",
            "   ",
            "162.159.192.1",
            "162.159.192.1:",
            ":2408",
            "162.159.192.1:0",
            "162.159.192.1:65536",
            "162.159.192.1:abc",
            "162.159.192.1:-1",
            "162.159.192.1:24 08",
            "host name:2408",
            "[::1]",
            "[::1]:notaport",
            "[bad::zz]:2408",
            "::1:2408",
            "foo..bar:2408",
            "-bad.example:2408",
            "bad-.example:2408",
            ".example.com:2408",
            "example.com.:2408",
            ("a" * 64) + ".example.com:2408",
        ]
        for raw in invalid:
            self.assertIsNone(PortalEndpoint.canonical(raw), raw)

    def test_endpoint_host(self):
        self.assertEqual(PortalEndpoint.host("162.159.192.1:2408"), "162.159.192.1")
        self.assertEqual(PortalEndpoint.host("Example.COM:2408"), "example.com")
        self.assertEqual(PortalEndpoint.host("[2606:4700::1111]:2408"), "2606:4700::1111")
        self.assertIsNone(PortalEndpoint.host(None))
        self.assertIsNone(PortalEndpoint.host("bad"))

    def test_key_canonical(self):
        self.assertEqual(PortalKey.canonical(PRIVATE_KEY), PRIVATE_KEY)
        self.assertEqual(PortalKey.canonical(f"  {PRIVATE_KEY}\n"), PRIVATE_KEY)
        self.assertEqual(PortalKey.canonical(PRIVATE_KEY.rstrip("=")), PRIVATE_KEY)
        self.assertTrue(PortalKey.is_valid(PUBLIC_KEY))
        self.assertEqual(PortalKey.canonical("A" * 43), "A" * 43 + "=")
        for raw in ("", "   ", "abc", "!" * 44, PRIVATE_KEY[:-2], PRIVATE_KEY + "A", PUBLIC_KEY[:-3] + "!" + "="):
            self.assertIsNone(PortalKey.canonical(raw), raw)
            self.assertFalse(PortalKey.is_valid(raw), raw)

    def test_ip_and_cidr(self):
        self.assertEqual(PortalIP.normalized_ipv4(" 1.2.3.4 "), "1.2.3.4")
        self.assertIsNone(PortalIP.normalized_ipv4("999.1.1.1"))
        self.assertEqual(PortalIP.normalized_ipv6("2606:4700:4700:0:0:0:0:1111"), "2606:4700:4700::1111")
        self.assertIsNone(PortalIP.normalized_ipv6("1.2.3.4"))
        self.assertEqual(PortalIP.normalized_ip("::"), "::")
        self.assertEqual(PortalIP.normalized_cidr("172.16.0.2"), "172.16.0.2/32")
        self.assertEqual(PortalIP.normalized_cidr("172.16.0.2/32"), "172.16.0.2/32")
        self.assertEqual(PortalIP.normalized_cidr("172.16.0.5/24"), "172.16.0.5/24")
        self.assertEqual(PortalIP.normalized_cidr("0.0.0.0/0"), "0.0.0.0/0")
        self.assertEqual(PortalIP.normalized_cidr("fd00::1"), "fd00::1/128")
        self.assertEqual(PortalIP.normalized_cidr("fd00:0:0:0::1/64"), "fd00::1/64")
        self.assertEqual(PortalIP.normalized_cidr("::/0"), "::/0")
        for raw in ("", " ", "10.0.0.0/33", "fd00::/129", "10.0.0.0/-1", "10.0.0.0/abc", "10.0.0.0/8/8", "example.com/24", "10.0.0.1/"):
            self.assertIsNone(PortalIP.normalized_cidr(raw), raw)

    def test_value_helpers(self):
        self.assertEqual(PortalValue.range("10-50", 100), (10, 50))
        self.assertEqual(PortalValue.range("7", 100), (7, 7))
        self.assertIsNone(PortalValue.range("50-10", 100))
        self.assertIsNone(PortalValue.range("1-2-3", 100))
        self.assertIsNone(PortalValue.range("-1", 100))
        self.assertEqual(PortalValue.canonical_range("7", 100), "7")
        self.assertEqual(PortalValue.canonical_range("7-7", 100), "7")
        self.assertEqual(PortalValue.canonical_range("010-050", 100), "10-50")
        self.assertIsNone(PortalValue.canonical_range("  ", 100))
        for raw in ("on", "ON", "1", "true", "yes", "y", "t"):
            self.assertTrue(PortalValue.bool(raw), raw)
            self.assertEqual(PortalValue.canonical_bool(raw), "on")
        for raw in ("off", "0", "false", "no", "n", "f"):
            self.assertFalse(PortalValue.bool(raw), raw)
            self.assertEqual(PortalValue.canonical_bool(raw), "off")
        self.assertIsNone(PortalValue.bool("maybe"))
        self.assertIsNone(PortalValue.bool(""))
        self.assertEqual(PortalValue.uint("0042", 100), 42)
        self.assertIsNone(PortalValue.uint("101", 100))
        self.assertIsNone(PortalValue.uint("+5", 100))
        self.assertEqual(PortalValue.split_list(" a, b ,, c "), ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
