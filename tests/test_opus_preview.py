import io
import sys
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wechat_decrypt_tool.media_helpers import _convert_silk_to_browser_audio


class OpusPreviewTests(unittest.TestCase):
    header = b"#!OPUS_RAW_V1\x02\x01\x00"
    silence = b"\x03\x00\xf8\xff\xfe"

    def test_opus_packets(self):
        audio, ext, mime = _convert_silk_to_browser_audio(
            self.header + self.silence * 3, preferred_format="wav"
        )
        self.assertEqual((ext, mime), ("wav", "audio/wav"))
        with wave.open(io.BytesIO(audio)) as wav:
            self.assertEqual(wav.getnchannels(), 1)
            self.assertEqual(wav.getnframes(), wav.getframerate() * 60 // 1000)

    def test_truncated_packet_does_not_return_partial_wav(self):
        data = self.header + self.silence + self.silence[:-1]
        self.assertEqual(_convert_silk_to_browser_audio(data, preferred_format="wav")[0], data)
