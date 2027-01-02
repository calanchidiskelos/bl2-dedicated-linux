"""Apply the native audio and log settings to the disposable BL2 INI."""


def audio_settings(data):
    mute=b'bMuteAudioWhenNotInFocus=TRUE'
    if data.count(mute)!=1 or data.count(b'[Core.System]')!=1:
        raise ValueError('Unexpected audio defaults')
    data=data.replace(mute,b'bMuteAudioWhenNotInFocus=FALSE')
    data=data.replace(b'[Core.System]',b'[Core.System]\r\n-Suppress=DevAudio')
    for key in (b'DevDialog',b'DevSubtitle',b'Sound'):
        data=data.replace(b'+Suppress='+key+b'\r\n',b'-Suppress='+key+b'\r\n')
    return data
