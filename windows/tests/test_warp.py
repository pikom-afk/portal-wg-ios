"""Тесты генератора Cloudflare WARP (без сети: HTTP-запросы подменяются)."""

from __future__ import annotations

import json
import unittest

from _support import PUBLIC_KEY

from portalwg.config import PortalTunnelConfiguration
from portalwg.warp import (
    WARPEndpoint,
    WARPGenerationOptions,
    WARPGenerationResult,
    WARPGenerator,
    WARPGeneratorError,
    WARPPreset,
)

REGISTRATION_ID = "reg-id-123"
TOKEN = "Bearer-token-456"
V4 = "172.16.0.2"
V6 = "2606:4700:110:8a36::1"
PEER_HOST = "162.159.192.1:2408"


def registration_body(**overrides) -> dict:
    result = {
        "id": REGISTRATION_ID,
        "token": TOKEN,
        "config": {
            "interface": {"addresses": {"v4": V4, "v6": V6}},
            "peers": [{"public_key": PUBLIC_KEY, "endpoint": {"host": PEER_HOST}}],
        },
    }
    result.update(overrides)
    return {"result": result}


def json_bytes(obj) -> bytes:
    return json.dumps(obj).encode("utf-8")


class FakeHTTP:
    """Очередь ответов/исключений по (method, url) и журнал запросов."""

    def __init__(self):
        self.calls = []
        self.responses = []

    def add(self, status: int, data: bytes = b""):
        self.responses.append(("response", status, data))

    def add_json(self, status: int, obj):
        self.responses.append(("response", status, json_bytes(obj)))

    def add_network(self, message: str = "timed out"):
        self.responses.append(("error", WARPGeneratorError("network", message)))

    def __call__(self, url, method, body, headers):
        self.calls.append({"url": url, "method": method, "body": body, "headers": dict(headers)})
        if not self.responses:
            raise AssertionError(f"неожиданный запрос {method} {url}")
        item = self.responses.pop(0)
        if item[0] == "error":
            raise item[1]
        return item[1], item[2]


def make_generator(http: FakeHTTP) -> WARPGenerator:
    generator = WARPGenerator(log=False)
    generator._request = http
    return generator


class WARPPresetTests(unittest.TestCase):
    def test_preset_values(self):
        self.assertEqual(WARPPreset.api_base_url, "https://api.cloudflareclient.com")
        self.assertEqual(WARPPreset.api_versions, ["v0i1909051800", "v0a2158"])
        self.assertEqual(WARPPreset.api_user_agent, "okhttp/3.12.1")
        self.assertEqual(WARPPreset.api_client_version, "a-6.30.0")
        self.assertEqual(WARPPreset.default_peer_public_key, "bmXOC+F1FxEMF9dyiK2H5/1SUtzH0JuVo51h2wPfgyo=")
        self.assertEqual(WARPPreset.default_endpoint.address, "162.159.192.1:2408")
        self.assertEqual(WARPPreset.fallback_endpoint, "162.159.192.1:2408")
        self.assertEqual(len(WARPPreset.endpoints), 9)
        self.assertTrue(all(isinstance(e, WARPEndpoint) for e in WARPPreset.endpoints))
        self.assertEqual(
            WARPPreset.dns_servers,
            ["1.1.1.1", "1.0.0.1", "2606:4700:4700::1111", "2606:4700:4700::1001"],
        )
        self.assertEqual(WARPPreset.allowed_ips, ["0.0.0.0/0", "::/0"])
        self.assertEqual(WARPPreset.mtu, "1280")
        self.assertEqual(WARPPreset.persistent_keepalive, "25")
        self.assertEqual(WARPPreset.junk_packet_count, "120")
        self.assertEqual(WARPPreset.junk_packet_min_size, "23")
        self.assertEqual(WARPPreset.junk_packet_max_size, "911")
        self.assertEqual(WARPPreset.init_packet_junk_size, "0")
        self.assertEqual(WARPPreset.response_packet_junk_size, "0")
        self.assertEqual(WARPPreset.magic_headers, ["1", "2", "3", "4"])
        self.assertTrue(WARPPreset.quic_signature.startswith("<b 0x"))
        self.assertGreater(len(WARPPreset.quic_signature), 1000)

    def test_error_descriptions(self):
        self.assertIn("Некорректный эндпоинт", WARPGeneratorError("invalid_endpoint", "bad").message)
        self.assertIn("Сетевая ошибка", WARPGeneratorError("network", "boom").message)
        self.assertIn("ошибку 500", WARPGeneratorError("server", (500, "fail")).message)
        self.assertIn("ограничил частоту", WARPGeneratorError("rate_limited", "fail").message)
        self.assertIn("Неожиданный ответ", WARPGeneratorError("invalid_response", "x").message)
        self.assertIn("собрать конфигурацию", WARPGeneratorError("configuration", "x").message)
        self.assertEqual(WARPGeneratorError("other", "x", "своё").message, "своё")
        self.assertEqual(str(WARPGeneratorError("other", "детали")), "детали")


class GenerateFlowTests(unittest.TestCase):
    def standard_http(self, *, patch_status=200, patch_body=None) -> FakeHTTP:
        http = FakeHTTP()
        http.add_json(200, registration_body())
        if patch_body is None:
            patch_body = {"result": {"warp_enabled": True}}
        http.add_json(patch_status, patch_body)
        return http

    def test_full_flow_with_quic_signature(self):
        http = self.standard_http()
        result = make_generator(http).generate()

        self.assertIsInstance(result, WARPGenerationResult)
        self.assertEqual(len(http.calls), 2)
        register, patch = http.calls

        self.assertEqual(register["method"], "POST")
        self.assertEqual(register["url"], "https://api.cloudflareclient.com/v0i1909051800/reg")
        reg_body = json.loads(register["body"].decode("utf-8"))
        self.assertEqual(reg_body["install_id"], "")
        self.assertEqual(reg_body["fcm_token"], "")
        self.assertEqual(reg_body["type"], "ios")
        self.assertEqual(reg_body["locale"], "en_US")
        self.assertRegex(reg_body["tos"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
        self.assertEqual(register["headers"]["Content-Type"], "application/json")
        self.assertEqual(register["headers"]["Accept"], "application/json")
        self.assertEqual(register["headers"]["User-Agent"], "okhttp/3.12.1")
        self.assertEqual(register["headers"]["CF-Client-Version"], "a-6.30.0")
        self.assertNotIn("Authorization", register["headers"])

        self.assertEqual(patch["method"], "PATCH")
        self.assertEqual(
            patch["url"],
            f"https://api.cloudflareclient.com/v0i1909051800/reg/{REGISTRATION_ID}",
        )
        self.assertEqual(patch["headers"]["Authorization"], f"Bearer {TOKEN}")
        self.assertEqual(json.loads(patch["body"].decode("utf-8")), {"warp_enabled": True})

        self.assertTrue(result.profile_name.startswith("WARP "))
        self.assertEqual(result.assigned_ipv4, V4)
        self.assertEqual(result.assigned_ipv6, V6)
        self.assertEqual(result.peer_public_key, PUBLIC_KEY)
        self.assertEqual(result.endpoint, "162.159.192.1:2408")
        self.assertTrue(result.warp_enabled)
        self.assertTrue(result.include_i1)
        self.assertEqual(result.notes, [])

        config = result.config
        self.assertIsInstance(config, PortalTunnelConfiguration)
        self.assertEqual(config.name, result.profile_name)
        self.assertTrue(config.uses_amnezia_obfuscation)
        self.assertEqual(config.peers[0].endpoint, "162.159.192.1:2408")
        # Приватный ключ — валидный X25519 (32 байта в base64).
        self.assertEqual(len(config.interface.private_key), 44)

        text = result.config_text
        self.assertEqual(text, config.serialized())
        for fragment in (
            "Jc = 120\n",
            "Jmin = 23\n",
            "Jmax = 911\n",
            "S1 = 0\n",
            "S2 = 0\n",
            "H1 = 1\n",
            "H2 = 2\n",
            "H3 = 3\n",
            "H4 = 4\n",
            "I1 = <b 0x",
            "DNS = 1.1.1.1, 1.0.0.1, 2606:4700:4700::1111, 2606:4700:4700::1001\n",
            "MTU = 1280\n",
            "Endpoint = 162.159.192.1:2408\n",
            "PersistentKeepalive = 25\n",
            "AllowedIPs = 0.0.0.0/0, ::/0\n",
            "Address = 172.16.0.2/32, 2606:4700:110:8a36::1/128\n",
            f"PublicKey = {PUBLIC_KEY}\n",
        ):
            self.assertIn(fragment, text)
        self.assertNotIn("S3 =", text)
        self.assertNotIn("S4 =", text)
        self.assertNotIn("I2 =", text)
        self.assertNotIn("PresharedKey =", text)
        self.assertGreater(len(text.encode("utf-8")), 2500)
        # Текст разбирается обратно без потерь.
        reparsed = PortalTunnelConfiguration.parse(text)
        reparsed.validate_for_use()
        self.assertEqual(reparsed.serialized(), text)

    def test_custom_endpoint_without_signature(self):
        http = self.standard_http()
        result = make_generator(http).generate(
            WARPGenerationOptions(endpoint="162.159.193.1:2408", include_quic_signature=False)
        )
        self.assertEqual(result.endpoint, "162.159.193.1:2408")
        self.assertEqual(result.config.peers[0].endpoint, "162.159.193.1:2408")
        self.assertFalse(result.include_i1)
        self.assertIn("Endpoint = 162.159.193.1:2408\n", result.config_text)
        self.assertNotIn("I1 = <b", result.config_text)
        self.assertNotIn("I1 =", result.config_text)
        self.assertIsNone(result.config.interface.special_junk1)
        self.assertTrue(result.config.uses_amnezia_obfuscation)  # за счёт Jc/Jmin/Jmax/H1–H4
        self.assertLess(len(result.config_text.encode("utf-8")), 2200)
        self.assertGreater(len(result.config_text.encode("utf-8")), 100)

    def test_endpoint_is_canonicalized(self):
        http = self.standard_http()
        result = make_generator(http).generate(WARPGenerationOptions(endpoint="  ENGAGE.CloudflareClient.com:2408 "))
        self.assertEqual(result.endpoint, "engage.cloudflareclient.com:2408")

    def test_invalid_endpoint_makes_no_requests(self):
        http = FakeHTTP()
        generator = make_generator(http)
        for endpoint in ("not-an-endpoint", "162.159.192.1", "host:99999", "   bad  "):
            with self.assertRaises(WARPGeneratorError) as ctx:
                generator.generate(WARPGenerationOptions(endpoint=endpoint))
            self.assertEqual(ctx.exception.kind, "invalid_endpoint")
            self.assertEqual(ctx.exception.details, endpoint)
        self.assertEqual(http.calls, [])

    def test_empty_endpoint_uses_default(self):
        http = self.standard_http()
        result = make_generator(http).generate(WARPGenerationOptions(endpoint="   "))
        self.assertEqual(result.endpoint, "162.159.192.1:2408")

    def test_patch_204_means_enabled(self):
        http = FakeHTTP()
        http.add_json(200, registration_body())
        http.add(204, b"")
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertTrue(result.warp_enabled)
        self.assertEqual(result.notes, [])

    def test_patch_200_says_disabled_adds_note(self):
        http = self.standard_http(patch_body={"result": {"warp_enabled": False}})
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertFalse(result.warp_enabled)
        self.assertEqual(len(result.notes), 1)
        self.assertIn("warp_enabled", result.notes[0])
        self.assertIn("не подтвердил", result.notes[0])
        # Конфигурация всё равно возвращается.
        self.assertIn("Endpoint = 162.159.192.1:2408", result.config_text)

    def test_patch_without_boolean_defaults_to_enabled(self):
        http = self.standard_http(patch_body={"result": {"id": REGISTRATION_ID}})
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertTrue(result.warp_enabled)

    def test_patch_failure_keeps_config_with_note(self):
        http = self.standard_http(patch_status=500, patch_body={"errors": [{"message": "backend down"}]})
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertFalse(result.warp_enabled)
        self.assertEqual(len(result.notes), 1)
        self.assertIn("warp_enabled", result.notes[0])
        self.assertIn("500", result.notes[0])
        self.assertIn("backend down", result.notes[0])
        self.assertIn("Jc = 120", result.config_text)

    def test_patch_network_error_is_reported_in_notes(self):
        http = FakeHTTP()
        http.add_json(200, registration_body())
        http.add_network("connection reset")
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertFalse(result.warp_enabled)
        self.assertIn("connection reset", result.notes[0])

    def test_rate_limit_is_not_retried(self):
        http = FakeHTTP()
        http.add_json(429, {"errors": [{"message": "Too many requests"}]})
        with self.assertRaises(WARPGeneratorError) as ctx:
            make_generator(http).generate()
        error = ctx.exception
        self.assertEqual(error.kind, "rate_limited")
        self.assertIn("Too many requests", error.message)
        self.assertEqual(len(http.calls), 1)

    def test_unauthorized_is_not_retried(self):
        http = FakeHTTP()
        http.add_json(401, {"errors": [{"message": "Unauthorized"}]})
        with self.assertRaises(WARPGeneratorError) as ctx:
            make_generator(http).generate()
        error = ctx.exception
        self.assertEqual(error.kind, "server")
        self.assertEqual(error.details, (401, "Unauthorized"))
        self.assertEqual(len(http.calls), 1)

    def test_500_on_first_version_falls_back_to_second(self):
        http = FakeHTTP()
        http.add_json(500, {"message": "old api is down"})
        http.add_json(201, registration_body())
        http.add_json(200, {"result": {"warp_enabled": True}})
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertEqual(result.assigned_ipv4, V4)
        self.assertEqual(len(http.calls), 3)
        self.assertEqual(http.calls[0]["url"], "https://api.cloudflareclient.com/v0i1909051800/reg")
        self.assertEqual(http.calls[1]["url"], "https://api.cloudflareclient.com/v0a2158/reg")
        self.assertEqual(http.calls[2]["method"], "PATCH")
        self.assertEqual(
            http.calls[2]["url"],
            f"https://api.cloudflareclient.com/v0a2158/reg/{REGISTRATION_ID}",
        )
        self.assertEqual(http.calls[2]["headers"]["Authorization"], f"Bearer {TOKEN}")

    def test_network_failure_on_both_versions(self):
        http = FakeHTTP()
        http.add_network("first boom")
        http.add_network("second boom")
        with self.assertRaises(WARPGeneratorError) as ctx:
            make_generator(http).generate()
        error = ctx.exception
        self.assertEqual(error.kind, "network")
        self.assertIn("first boom", error.message)
        self.assertEqual(len(http.calls), 2)

    def test_network_failure_on_first_version_falls_back(self):
        http = FakeHTTP()
        http.add_network("first boom")
        http.add_json(200, registration_body())
        http.add_json(200, {"result": {"warp_enabled": True}})
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertEqual(result.assigned_ipv4, V4)
        self.assertEqual(len(http.calls), 3)

    def test_500_on_both_versions_reports_server(self):
        http = FakeHTTP()
        http.add_json(500, {"errors": [{"message": "first failure"}]})
        http.add(503, b"Service Unavailable")
        with self.assertRaises(WARPGeneratorError) as ctx:
            make_generator(http).generate()
        error = ctx.exception
        self.assertEqual(error.kind, "server")
        self.assertEqual(error.details[0], 500)
        self.assertIn("first failure", error.details[1])
        self.assertEqual(len(http.calls), 2)

    def test_success_without_id_or_token_fails_without_retry(self):
        for body in (
            {"result": {"token": TOKEN}},
            {"result": {"id": REGISTRATION_ID}},
            {"result": {"id": "", "token": ""}},
            {"result": {"id": 5, "token": TOKEN}},
        ):
            http = FakeHTTP()
            http.add_json(200, body)
            with self.assertRaises(WARPGeneratorError) as ctx:
                make_generator(http).generate()
            self.assertEqual(ctx.exception.kind, "invalid_response", body)
            self.assertEqual(len(http.calls), 1)

    def test_invalid_json_fails_without_retry(self):
        for raw in (b"<html>ok</html>", b"[]", b"null", b'"string"', b""):
            http = FakeHTTP()
            http.add(200, raw)
            with self.assertRaises(WARPGeneratorError) as ctx:
                make_generator(http).generate()
            self.assertEqual(ctx.exception.kind, "invalid_response", raw)
            self.assertEqual(len(http.calls), 1)

    def test_registration_without_config_fails(self):
        # В ответе обязательна config.interface.addresses.v4 — без неё конфигурация не собирается.
        http = FakeHTTP()
        http.add_json(200, {"result": {"id": REGISTRATION_ID, "token": TOKEN}})
        http.add_json(204, {})
        with self.assertRaises(WARPGeneratorError) as ctx:
            make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertEqual(ctx.exception.kind, "invalid_response")
        self.assertEqual(len(http.calls), 2)

    def test_registration_with_config_but_bad_peer_key_falls_back(self):
        body = registration_body()
        body["result"]["config"]["peers"][0]["public_key"] = "broken"
        body["result"]["config"]["peers"][0]["endpoint"] = {"host": "no-port"}
        http = FakeHTTP()
        http.add_json(200, body)
        http.add_json(200, {"result": {"warp_enabled": True}})
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertEqual(result.peer_public_key, WARPPreset.default_peer_public_key)
        self.assertEqual(result.endpoint, "162.159.192.1:2408")

    def test_registration_without_ipv4_fails_configuration(self):
        body = registration_body()
        del body["result"]["config"]["interface"]["addresses"]["v4"]
        http = FakeHTTP()
        http.add_json(200, body)
        http.add_json(200, {"result": {"warp_enabled": True}})
        # IPv4 обязателен для сборки конфигурации.
        with self.assertRaises(WARPGeneratorError) as ctx:
            make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertEqual(ctx.exception.kind, "invalid_response")

    def test_registration_with_ipv4_only(self):
        body = registration_body()
        del body["result"]["config"]["interface"]["addresses"]["v6"]
        http = FakeHTTP()
        http.add_json(200, body)
        http.add_json(200, {"result": {"warp_enabled": True}})
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertIsNone(result.assigned_ipv6)
        self.assertIn("Address = 172.16.0.2/32\n", result.config_text)
        self.assertNotIn("2606:4700:110", result.config_text)

    def test_registration_with_normalized_addresses(self):
        body = registration_body()
        body["result"]["config"]["interface"]["addresses"] = {
            "v4": " 172.16.0.7 ",
            "v6": "2606:4700:110:0:0:0:0:1",
        }
        http = FakeHTTP()
        http.add_json(200, body)
        http.add_json(200, {"result": {"warp_enabled": True}})
        result = make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertEqual(result.assigned_ipv4, "172.16.0.7")
        self.assertEqual(result.assigned_ipv6, "2606:4700:110::1")
        self.assertIn("Address = 172.16.0.7/32, 2606:4700:110::1/128\n", result.config_text)

    def test_registration_id_is_url_encoded_in_patch(self):
        body = registration_body(id="id/with space&x=1")
        http = FakeHTTP()
        http.add_json(200, body)
        http.add_json(200, {"result": {"warp_enabled": True}})
        make_generator(http).generate(WARPGenerationOptions(include_quic_signature=False))
        self.assertEqual(
            http.calls[1]["url"],
            "https://api.cloudflareclient.com/v0i1909051800/reg/id%2Fwith%20space&x=1",
        )


class PayloadParsingTests(unittest.TestCase):
    def test_unwrap_payload(self):
        unwrap = WARPGenerator._unwrap_payload
        self.assertIsNone(unwrap(None))
        self.assertIsNone(unwrap(b""))
        self.assertIsNone(unwrap(b"not json"))
        self.assertIsNone(unwrap(b"[1, 2]"))
        self.assertEqual(unwrap(b'{"result": {"a": 1}}'), {"a": 1})
        self.assertEqual(unwrap(b'{"a": 1}'), {"a": 1})
        self.assertEqual(unwrap(b'{"result": "not a dict", "a": 2}'), {"result": "not a dict", "a": 2})

    def test_error_message(self):
        message = WARPGenerator._error_message
        self.assertEqual(message(None, "HTTP 500"), "HTTP 500")
        self.assertEqual(message(b"garbage", "fallback"), "fallback")
        self.assertEqual(message(b'{"errors": [{"message": "one"}, {"message": "two"}, "three", 4]}', "fb"), "one; two; three")
        self.assertEqual(message(b'{"errors": [{"code": 1}]}', "fb"), "fb")
        self.assertEqual(message(b'{"message": "simple"}', "fb"), "simple")
        self.assertEqual(message(b'{"message": ""}', "fb"), "fb")
        self.assertEqual(message(b'{"errors": []}', "fb"), "fb")

    def test_extract_peer_and_addresses(self):
        self.assertEqual(WARPGenerator._extract_peer({}), (None, None))
        self.assertEqual(WARPGenerator._extract_peer({"config": {"peers": []}}), (None, None))
        key, endpoint = WARPGenerator._extract_peer(
            {"config": {"peers": [{"public_key": PUBLIC_KEY, "endpoint": {"host": "engage.cloudflareclient.com:2408"}}]}}
        )
        self.assertEqual((key, endpoint), (PUBLIC_KEY, "engage.cloudflareclient.com:2408"))
        key, endpoint = WARPGenerator._extract_peer({"config": {"peers": [{"public_key": 5, "endpoint": "host:1"}]}})
        self.assertEqual((key, endpoint), (None, None))
        self.assertEqual(WARPGenerator._extract_addresses({}), (None, None))
        self.assertEqual(
            WARPGenerator._extract_addresses(
                {"config": {"interface": {"addresses": {"v4": "1.2.3.4", "v6": 7}}}}
            ),
            ("1.2.3.4", None),
        )


if __name__ == "__main__":
    unittest.main()
