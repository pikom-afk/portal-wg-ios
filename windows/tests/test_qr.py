"""Тесты QR-сервиса: генерация изображения, распознавание и разбор payload."""

from __future__ import annotations

import base64
import tempfile
import unittest
import urllib.parse
from pathlib import Path

from _support import get_qapp, make_config

from portalwg.qr import QRCodeError, QRCodeService


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


class DecodePayloadTests(unittest.TestCase):
    def setUp(self):
        self.config = make_config(amnezia=False)
        self.raw = self.config.encode("utf-8")

    def test_raw_config_text(self):
        self.assertEqual(QRCodeService.decode_payload(self.config), self.config.strip())
        self.assertEqual(QRCodeService.decode_payload("  \n" + self.config + "\n "), self.config.strip())
        # Достаточно одного заголовка секции.
        self.assertEqual(QRCodeService.decode_payload("[Interface]\nPrivateKey = x"), "[Interface]\nPrivateKey = x")
        self.assertEqual(QRCodeService.decode_payload("  [peer]\nPublicKey = x  "), "[peer]\nPublicKey = x")

    def test_empty_and_garbage(self):
        for raw in ("", "   ", "\n\t", "hello world", "https://example.com/portalwg://x", "portalwg://"):
            self.assertIsNone(QRCodeService.decode_payload(raw), repr(raw))

    def test_base64_variants(self):
        encoded = _b64(self.raw)
        self.assertEqual(QRCodeService.decode_payload(encoded), self.config.strip())
        self.assertEqual(QRCodeService.decode_payload(encoded.rstrip("=")), self.config.strip())
        # Переносы строк и пробелы внутри base64 допустимы.
        wrapped = "\n".join(encoded[i:i + 40] for i in range(0, len(encoded), 40))
        self.assertEqual(QRCodeService.decode_payload(wrapped), self.config.strip())
        # base64url без паддинга и с ним.
        self.assertEqual(QRCodeService.decode_payload(_b64url(self.raw)), self.config.strip())
        self.assertEqual(
            QRCodeService.decode_payload(base64.urlsafe_b64encode(self.raw).decode("ascii")),
            self.config.strip(),
        )

    def test_base64_of_non_config_is_rejected(self):
        self.assertIsNone(QRCodeService.decode_payload(_b64(b"just some text, not a config")))
        self.assertIsNone(QRCodeService.decode_payload(_b64(b"\xff\xfe\x00bad utf8 [interface]")))
        self.assertIsNone(QRCodeService.decode_payload("!!!!"))

    def test_share_payload_roundtrip(self):
        share = QRCodeService.encode_share_payload(self.config)
        self.assertTrue(share.startswith("portalwg://import?data="))
        self.assertEqual(QRCodeService.decode_payload(share), self.config.strip())
        # Ссылка с фрагментом и дополнительными параметрами.
        self.assertEqual(QRCodeService.decode_payload(share + "#fragment"), self.config.strip())
        self.assertEqual(QRCodeService.decode_payload(share + "&source=qr"), self.config.strip())
        self.assertEqual(QRCodeService.decode_payload("PORTALWG://IMPORT?x=1&data=" + _b64url(self.raw)), self.config.strip())
        # Percent-encoding значения data.
        encoded = urllib.parse.quote(_b64(self.raw), safe="")
        self.assertEqual(QRCodeService.decode_payload(f"portalwg://import?data={encoded}"), self.config.strip())
        # '+' в data — это символ base64, а не пробел.
        plus_payload = base64.b64encode(b"\xfb\xff").decode("ascii")
        self.assertIn("+", plus_payload)
        self.assertIsNone(QRCodeService.decode_payload(f"portalwg://import?data={plus_payload}"))

    def test_import_url_edge_cases(self):
        for url in (
            "portalwg://import",
            "portalwg://import?",
            "portalwg://import?data=",
            "portalwg://import?data=%20%20",
            "portalwg://import?data=" + _b64url(b"not a config"),
            "portalwg://import?other=" + _b64url(self.raw),
        ):
            self.assertIsNone(QRCodeService.decode_payload(url), url)

    def test_decode_base64_flexible(self):
        payload = b"\x00\x01\x02\x03\xff"
        b64 = base64.b64encode(payload).decode("ascii")
        self.assertEqual(QRCodeService.decode_base64_flexible(b64), payload)
        self.assertEqual(QRCodeService.decode_base64_flexible(b64.rstrip("=")), payload)
        self.assertEqual(QRCodeService.decode_base64_flexible(" " + b64 + "\n"), payload)
        # '-' и '_' трактуются как '+' и '/'.
        self.assertEqual(QRCodeService.decode_base64_flexible("-_8"), b"\xfb\xff")
        for bad in ("", "   ", "A", "abcde", "ab cd e", "!!!", "YWJj!"):
            self.assertIsNone(QRCodeService.decode_base64_flexible(bad), bad)


class QRImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_qapp()

    def test_make_image_and_decode_from_pil(self):
        from PIL import Image

        text = "portalwg://import?data=" + _b64url(make_config().encode("utf-8"))
        image = QRCodeService.make_image(text)
        self.assertIsInstance(image, Image.Image)
        self.assertEqual(image.mode, "RGB")
        self.assertEqual(image.width, image.height)
        self.assertGreaterEqual(image.width, 100)
        # Белая тихая зона по углам.
        self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
        decoded = QRCodeService.decode_qr_from_pil(image)
        self.assertEqual(decoded, text)

    def test_make_image_strips_and_validates(self):
        with self.assertRaises(QRCodeError) as ctx:
            QRCodeService.make_image("")
        self.assertEqual(ctx.exception.kind, "empty")
        self.assertIn("пуста", str(ctx.exception))
        with self.assertRaises(QRCodeError) as ctx:
            QRCodeService.make_image("   \n\t ")
        self.assertEqual(ctx.exception.kind, "empty")

        too_big = "x" * 2201
        with self.assertRaises(QRCodeError) as ctx:
            QRCodeService.make_image(too_big)
        error = ctx.exception
        self.assertEqual(error.kind, "too_large")
        self.assertEqual(error.details, (2201, 2200))
        self.assertIn("2201", str(error))
        self.assertIn("2200", str(error))
        self.assertIn("QR", str(error))

        QRCodeService.make_image("y" * 100, max_byte_count=100)
        with self.assertRaises(QRCodeError) as ctx:
            QRCodeService.make_image("y" * 101, max_byte_count=100)
        self.assertEqual(ctx.exception.kind, "too_large")

    def test_qrcode_error_descriptions(self):
        self.assertIn("изображение", QRCodeError("generation_failed").message)
        self.assertIn("не распознан", QRCodeError("not_recognized").message)
        self.assertEqual(QRCodeError("custom", "детали").message, "детали")
        self.assertEqual(str(QRCodeError("custom", "детали", "своё сообщение")), "своё сообщение")

    def test_decode_from_file_array_and_qimage(self):
        import numpy as np
        from PIL import Image
        from PySide6.QtGui import QImage

        text = "portalwg://import?data=" + _b64url(make_config(amnezia=False).encode("utf-8"))
        image = QRCodeService.make_image(text)

        with tempfile.TemporaryDirectory(prefix="portalwg-qr-") as tmp:
            png = Path(tmp) / "code.png"
            image.save(png)
            self.assertEqual(QRCodeService.decode_qr_from_file(str(png)), text)
            # И через PIL (запасной путь для форматов, которые не читает OpenCV).
            self.assertEqual(QRCodeService.decode_qr_from_pil(Image.open(png)), text)
            # Не-картинка и отсутствующий файл не роняют сервис.
            text_file = Path(tmp) / "note.txt"
            text_file.write_text("not an image", encoding="utf-8")
            self.assertIsNone(QRCodeService.decode_qr_from_file(str(text_file)))
            self.assertIsNone(QRCodeService.decode_qr_from_file(str(Path(tmp) / "missing.png")))

        rgb = np.asarray(image.convert("RGB"))
        self.assertEqual(QRCodeService.decode_qr_from_array(rgb), text)
        bgr = rgb[:, :, ::-1].copy()
        self.assertEqual(QRCodeService.decode_qr_from_array(bgr), text)
        # Пустая/однотонная картинка — None, без исключений.
        blank = np.full((64, 64, 3), 255, dtype=np.uint8)
        self.assertIsNone(QRCodeService.decode_qr_from_array(blank))

        # QImage Format_RGB888 из PIL-массива.
        raw = image.convert("RGB").tobytes("raw", "RGB")
        qimage = QImage(raw, image.width, image.height, image.width * 3, QImage.Format.Format_RGB888)
        self.assertEqual(QRCodeService.decode_qr_from_qimage(qimage), text)
        # Невалидный QImage.
        self.assertIsNone(QRCodeService.decode_qr_from_qimage(QImage()))


if __name__ == "__main__":
    unittest.main()
