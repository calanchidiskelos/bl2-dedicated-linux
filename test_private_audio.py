import unittest
from private_audio import audio_settings


class PrivateAudioTests(unittest.TestCase):
    def test_only_known_defaults(self):
        data=b'[Core.System]\r\n+Suppress=DevDialog\r\nbMuteAudioWhenNotInFocus=TRUE\r\n'
        self.assertIn(b'-Suppress=DevDialog',audio_settings(data))
        self.assertIn(b'bMuteAudioWhenNotInFocus=FALSE',audio_settings(data))
        with self.assertRaises(ValueError):audio_settings(data+data)

    def test_windows_ini_keeps_crlf_and_unrelated_entries(self):
        source = (b"[Core.System]\r\n+Suppress=Sound\r\n+Suppress=DevSubtitle\r\n"
                  b"+Suppress=Other\r\n[Engine.AudioDevice]\r\nbMuteAudioWhenNotInFocus=TRUE\r\n")
        expected = (b"[Core.System]\r\n-Suppress=DevAudio\r\n-Suppress=Sound\r\n-Suppress=DevSubtitle\r\n"
                    b"+Suppress=Other\r\n[Engine.AudioDevice]\r\nbMuteAudioWhenNotInFocus=FALSE\r\n")
        self.assertEqual(audio_settings(source), expected)
        with self.assertRaises(ValueError):
            audio_settings(expected)
