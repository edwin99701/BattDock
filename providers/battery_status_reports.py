"""固定长度的厂商电量报告。来源及版本见 SUPPORTED_DEVICES.md。"""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Sample:
    level: int | None
    charging: bool = False
    full: bool = False


@dataclass(frozen=True)
class StatusReport:
    request: bytes
    input_id: int
    length: int
    timeout_ms: int
    decode: Callable[[bytes], Sample | None]
    output_length: int | None = None

    @property
    def write_length(self) -> int:
        return self.output_length or self.length


def _atk_keyboard(frame: bytes) -> Sample | None:
    if not frame.startswith(b"\x02\x96\x24"):
        return None
    level, status = frame[3:5]
    if status == 1:
        return Sample(None, charging=True)
    if status == 0 and 1 <= level <= 100:
        return Sample(level)
    return None


def _packed_battery(value: int) -> Sample | None:
    level = value & 0x7F
    return Sample(level, bool(value & 0x80)) if level <= 100 else None


def _nuphy_wh80(frame: bytes) -> Sample | None:
    if (frame[:3] == b"\xAA\x05\x00" and frame[4:8] == b"\x01\x20\x00\x00"
            and frame[3] == (sum(frame[4:]) & 255)):
        return _packed_battery(frame[8])
    return None


def _akko_mouse(frame: bytes) -> Sample | None:
    if frame[0] == 4 and frame[3] == 0x1A and frame[8] <= 100:
        return Sample(frame[8], bool(frame[9]))
    return None


def _vgn_ldms(frame: bytes) -> Sample | None:
    if frame.startswith(b"\xA0\x02\x25") and 1 <= frame[3] <= 100:
        return Sample(frame[3])
    return None


def _logitech_g325(frame: bytes) -> Sample | None:
    if (frame[:3] == b"\x50\x23\x0B" and frame[5] == 0x10 and frame[9:11] == b"\x07\x0A"
            and 1 <= frame[12] <= 100 and frame[13] in (0, 2)):
        return Sample(frame[12], frame[13] == 2)
    return None


def _keychron_mouse(frame: bytes) -> Sample | None:
    if frame.startswith(b"\xB4\x06") and frame[20] & 0x7F:
        return _packed_battery(frame[20])
    return None


# iControl 协议把高半字节置换，低半字节异或 8。
_BEITONG_HIGH_NIBBLE = (0, 4, 6, 9, 12, 14, 2, 10, 15, 7, 1, 13, 5, 11, 8, 3)


def _beitong_kp20(frame: bytes) -> Sample | None:
    if not frame.startswith(b"\x02\xAD") or frame[3] != 8 or frame[4] not in (8, 9):
        return None
    high, low = divmod(frame[2], 16)
    level = (_BEITONG_HIGH_NIBBLE[high] << 4) | (low ^ 8)
    return Sample(level, frame[4] == 9) if level <= 100 else None


def _ajazz_ak820_max(frame: bytes) -> Sample | None:
    if frame.startswith(b"\x20\x01\x00") and 1 <= frame[3] <= 100:
        return Sample(frame[3])
    return None


def sapjoy_battery_level(frame: bytes) -> int | None:
    if len(frame) == 64 and frame[0] == 6 and frame[2:4] == b"\x0A\x01" and 14 <= frame[1] < 64:
        return frame[13]
    return None


def _gamesir_sapjoy(frame: bytes) -> Sample | None:
    level = sapjoy_battery_level(frame)
    if level == 255:
        return Sample(None, charging=True)
    return Sample(level) if level is not None and 1 <= level <= 100 else None


STATUS_REPORTS = {
    "atk-hfd": StatusReport(bytes.fromhex("00 02 96 24"), 0, 33, 1000, _atk_keyboard),
    "nuphy-wh80": StatusReport(bytes.fromhex("00 55 05 00 21 01 20"), 0, 65, 400, _nuphy_wh80),
    "akko-evision": StatusReport(bytes.fromhex("04 72 00 1A 03 00 00 55"), 4, 64, 500, _akko_mouse),
    "vgn-ldms": StatusReport(bytes.fromhex("A0 02 25"), 0xA0, 33, 500, _vgn_ldms),
    "g325": StatusReport(bytes.fromhex("50 23 0B 00 03 1A 00 03 00 07 0A"), 0x50, 64, 500, _logitech_g325),
    "keychron-status": StatusReport(bytes.fromhex("B3 06"), 0xB4, 64, 500, _keychron_mouse),
    "beitong-kp20": StatusReport(bytes.fromhex("02 AD"), 2, 64, 800, _beitong_kp20),
    "gamesir-sapjoy": StatusReport(bytes.fromhex("07 03 0A 01"), 6, 64, 650, _gamesir_sapjoy, output_length=32),
    "ajazz-ak820-max": StatusReport(bytes.fromhex("00 20 01").ljust(32, b"\x00") + b"\x21",
                                   0, 33, 400, _ajazz_ak820_max),
}
