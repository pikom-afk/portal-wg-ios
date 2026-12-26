"""Генерация и разбор QR-кодов с конфигурациями (порт QRCodeService.swift)."""

from __future__ import annotations

import base64
import urllib.parse
from typing import Any, List, Optional

from . import constants


class QRCodeError(Exception):
    def __init__(self, kind: str, details: Any = None, message: str = ""):
        super().__init__(message or str(details))
        self.kind = kind
        self.details = details
        self.message = message or self._describe()

    def _describe(self) -> str:
        if self.kind == "empty":
            return "Нет данных для QR-кода: конфигурация пуста."
        if self.kind == "too_large":
            byte_count, limit = self.details
            return (
                f"Конфигурация занимает {byte_count} байт — это больше, чем надёжно помещается в QR-код "
                f"(до {limit} байт). Длинные поля I1–I5 (особенно сигнатура I1 у WARP) сильно увеличивают размер. "
                "Сгенерируйте WARP без сигнатуры I1, сохраните профиль в файл .conf или поделитесь им другим способом."
            )
        if self.kind == "generation_failed":
            return "Не удалось сформировать изображение QR-кода."
        if self.kind == "not_recognized":
            return "QR-код не распознан на изображении."
        return str(self.details)

    def __str__(self) -> str:
        return self.message


class QRCodeService:
    """Генерация изображения QR и понимание payload из сканера/буфера/ссылки."""

    max_payload_bytes = 2200

    # ---------------------------------------------------------------- Генерация

    @staticmethod
    def make_image(raw_text: str, max_byte_count: int = max_payload_bytes):
        """Создаёт PIL.Image (RGB, белый фон, чёрные модули) с тихой зоной 6 модулей."""
        payload = (raw_text or "").strip()
        if not payload:
            raise QRCodeError("empty")
        byte_count = len(payload.encode("utf-8"))
        if byte_count > max_byte_count:
            raise QRCodeError("too_large", (byte_count, max_byte_count))
        try:
            import qrcode
            from PIL import Image
        except Exception as exc:  # noqa: BLE001
            raise QRCodeError("generation_failed", exc) from exc

        try:
            qr = qrcode.QRCode(
                version=None,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=1,
                border=6,
            )
            qr.add_data(payload.encode("utf-8"))
            qr.make(fit=True)
            matrix: List[List[bool]] = qr.get_matrix()
            total_modules = len(matrix)
            if total_modules <= 0:
                raise QRCodeError("generation_failed")
            scale = max(4, min(16, 1200 // total_modules))
            small = Image.new("L", (total_modules, total_modules), 255)
            pixels = small.load()
            for row_index, row in enumerate(matrix):
                for col_index, module in enumerate(row):
                    if module:
                        pixels[col_index, row_index] = 0
            size = total_modules * scale
            scaled = small.resize((size, size), Image.NEAREST)
            return scaled.convert("RGB")
        except QRCodeError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise QRCodeError("generation_failed", exc) from exc

    # ------------------------------------------------------------- Разбор payload

    @staticmethod
    def decode_payload(raw: str) -> Optional[str]:
        """Понимает: текст .conf, base64/base64url от него и ссылку portalwg://import?data=..."""
        trimmed = (raw or "").strip()
        if not trimmed:
            return None
        if trimmed.lower().startswith(f"{constants.URL_SCHEME}://"):
            return QRCodeService._config_text_from_import_url(trimmed)
        if QRCodeService._looks_like_config(trimmed):
            return trimmed
        decoded = QRCodeService.decode_base64_flexible(trimmed)
        if decoded is not None:
            try:
                text = decoded.decode("utf-8").strip()
            except UnicodeDecodeError:
                text = ""
            if text and QRCodeService._looks_like_config(text):
                return text
        return None

    @staticmethod
    def _config_text_from_import_url(raw: str) -> Optional[str]:
        scheme, sep, rest = raw.partition("://")
        if not sep or scheme.lower() != constants.URL_SCHEME:
            return None
        query = ""
        if "?" in rest:
            query = rest.split("?", 1)[1]
        if "#" in query:
            query = query.split("#", 1)[0]
        data_value: Optional[str] = None
        for pair in query.split("&"):
            if not pair:
                continue
            key, _, value = pair.partition("=")
            try:
                decoded_key = urllib.parse.unquote_plus(key)
            except Exception:  # noqa: BLE001
                decoded_key = key
            if decoded_key.lower() == "data":
                # '+' в base64 не должен превращаться в пробел — только percent-decoding.
                data_value = urllib.parse.unquote(value)
                break
        if not data_value:
            return None
        decoded = QRCodeService.decode_base64_flexible(data_value)
        if decoded is not None:
            try:
                text = decoded.decode("utf-8").strip()
            except UnicodeDecodeError:
                text = ""
            if text and QRCodeService._looks_like_config(text):
                return text
        if QRCodeService._looks_like_config(data_value):
            return data_value
        return None

    @staticmethod
    def _looks_like_config(text: str) -> bool:
        lowered = text.lower()
        return "[interface]" in lowered or "[peer]" in lowered

    @staticmethod
    def decode_base64_flexible(raw: str) -> Optional[bytes]:
        candidate = "".join(ch for ch in (raw or "") if not ch.isspace())
        if not candidate:
            return None
        candidate = candidate.replace("-", "+").replace("_", "/")
        remainder = len(candidate) % 4
        if remainder == 1:
            return None
        if remainder > 0:
            candidate += "=" * (4 - remainder)
        try:
            return base64.b64decode(candidate.encode("ascii"), validate=True)
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def encode_share_payload(config_text: str) -> str:
        """Ссылка portalwg://import?data=<base64url> для обмена конфигурацией."""
        encoded = base64.urlsafe_b64encode(config_text.encode("utf-8")).decode("ascii").rstrip("=")
        return f"{constants.URL_SCHEME}://import?data={encoded}"

    # -------------------------------------------------------- Декодирование картинок

    @staticmethod
    def decode_qr_from_array(bgr) -> Optional[str]:
        """Ищет QR-код на BGR-массиве numpy (OpenCV). Возвращает текст или None."""
        try:
            import cv2
        except Exception:  # noqa: BLE001
            return None
        detector = cv2.QRCodeDetector()
        try:
            data, _points, _ = detector.detectAndDecode(bgr)
            if data:
                return data
        except Exception:  # noqa: BLE001
            pass
        try:
            ok, decoded_info, _points, _straight = detector.detectAndDecodeMulti(bgr)
            if ok:
                for item in decoded_info:
                    if item:
                        return item
        except Exception:  # noqa: BLE001
            pass
        # Повтор на увеличенном изображении (мелкий QR на скриншоте).
        try:
            h, w = bgr.shape[:2]
            if 0 < h < 800 and 0 < w < 800:
                enlarged = cv2.resize(bgr, (w * 2, h * 2), interpolation=cv2.INTER_NEAREST)
                data, _points, _ = detector.detectAndDecode(enlarged)
                if data:
                    return data
        except Exception:  # noqa: BLE001
            pass
        return None

    @staticmethod
    def decode_qr_from_pil(image) -> Optional[str]:
        try:
            import numpy as np
        except Exception:  # noqa: BLE001
            return None
        rgb = image.convert("RGB")
        arr = np.asarray(rgb)
        bgr = arr[:, :, ::-1].copy()
        return QRCodeService.decode_qr_from_array(bgr)

    @staticmethod
    def decode_qr_from_file(path: str) -> Optional[str]:
        try:
            import cv2
        except Exception:  # noqa: BLE001
            return None
        try:
            img = cv2.imdecode(__import__("numpy").fromfile(path, dtype=__import__("numpy").uint8), cv2.IMREAD_COLOR)
        except Exception:  # noqa: BLE001
            img = None
        if img is None:
            try:
                from PIL import Image
                with Image.open(path) as pil:
                    return QRCodeService.decode_qr_from_pil(pil)
            except Exception:  # noqa: BLE001
                return None
        return QRCodeService.decode_qr_from_array(img)

    @staticmethod
    def decode_qr_from_qimage(qimage) -> Optional[str]:
        """Декодирует QR из QImage (скриншот экрана или загруженное изображение)."""
        try:
            import cv2
            import numpy as np
            from PySide6.QtGui import QImage
        except Exception:  # noqa: BLE001
            return None
        img = qimage.convertToFormat(QImage.Format.Format_RGB888)
        width, height = img.width(), img.height()
        if width <= 0 or height <= 0:
            return None
        bytes_per_line = img.bytesPerLine()
        buffer = img.constBits()
        if hasattr(buffer, "tobytes"):
            raw = buffer.tobytes()
        else:
            raw = bytes(buffer)
        needed = bytes_per_line * height
        if len(raw) < needed:
            return None
        arr = np.frombuffer(raw[:needed], dtype=np.uint8).reshape((height, bytes_per_line))
        arr = arr[:, : width * 3].reshape((height, width, 3))
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        return QRCodeService.decode_qr_from_array(bgr)
