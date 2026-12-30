import unittest
from private_audio import audio_settings,audio_stats


class PrivateAudioTests(unittest.TestCase):
    def test_only_known_defaults(self):
        data=b'[Core.System]\r\n+Suppress=DevDialog\r\nbMuteAudioWhenNotInFocus=TRUE\r\n'
        self.assertIn(b'-Suppress=DevDialog',audio_settings(data))
        self.assertIn(b'bMuteAudioWhenNotInFocus=FALSE',audio_settings(data))
        with self.assertRaises(ValueError):audio_settings(data+data)

    def test_no_real_devices(self):
        def node(kind,name):
            return dict(type='PipeWire:Interface:Node',info=dict(state='running',
                props={'media.class':kind,'node.name':name}))
        sink=node('Audio/Sink','auto_null')
        self.assertEqual(audio_stats([sink,node('Stream/Output/Audio','test')]),
                         dict(sink=True,streams=1,playing=1))
        for unexpected in (node('Audio/Source','mic'),node('Audio/Sink','real'),sink):
            with self.assertRaises(RuntimeError):audio_stats([sink,unexpected])
