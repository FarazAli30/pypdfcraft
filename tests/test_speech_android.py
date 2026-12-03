"""plyer on Android/Pydroid: 'importable' is not 'works' (Pydroid's terminal mode has no JNI)."""
import sys
import types

import pytest

from pypdfcraft import speech


def _fake_plyer(monkeypatch, implemented):
    """A stand-in for plyer whose speech is either the empty facade (cannot speak) or a real implementation."""
    class TTS:                                              # plyer.facades.TTS
        def _speak(self, **kwargs):
            raise NotImplementedError()

        def speak(self, message=""):
            self._speak(message=message)

    class Real(TTS):
        spoken = []

        def _speak(self, **kwargs):
            Real.spoken.append(kwargs["message"])

    plyer, facades = types.ModuleType("plyer"), types.ModuleType("plyer.facades")
    facades.TTS = TTS
    plyer.facades = facades
    plyer.tts = Real() if implemented else TTS()
    monkeypatch.setitem(sys.modules, "plyer", plyer)
    monkeypatch.setitem(sys.modules, "plyer.facades", facades)
    monkeypatch.setattr(speech.PlyerBackend, "_works", None)
    return plyer.tts


def test_plyer_that_cannot_speak_is_not_available(monkeypatch):
    _fake_plyer(monkeypatch, implemented=False)
    assert speech.PlyerBackend().available() is False


def test_plyer_that_can_speak_is_available_and_speaks(monkeypatch):
    tts = _fake_plyer(monkeypatch, implemented=True)
    assert speech.PlyerBackend().available() is True
    speech.PlyerBackend().speak("hello", rate=1000.0)       # huge rate -> no waiting
    assert type(tts).spoken == ["hello"]


def test_probe_is_quiet(monkeypatch, capsys):
    _fake_plyer(monkeypatch, implemented=False)
    speech.PlyerBackend().available()
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_pydroid_gets_an_actionable_message(monkeypatch):
    _fake_plyer(monkeypatch, implemented=False)
    monkeypatch.setattr(speech, "_is_android", lambda: True)
    monkeypatch.setattr(speech, "_is_pydroid", lambda: True)
    monkeypatch.setattr(speech.TermuxBackend, "available", lambda self: False)
    monkeypatch.setattr(speech.Pyttsx3Backend, "available", lambda self: False)
    with pytest.raises(speech.NoSpeechEngine, match="import tkinter"):
        speech.get_backend()
    with pytest.raises(speech.NoSpeechEngine, match="import tkinter"):
        speech.get_backend("plyer")


def test_speak_failure_is_a_clear_error_not_notimplemented(monkeypatch):
    _fake_plyer(monkeypatch, implemented=False)
    with pytest.raises(speech.NoSpeechEngine):
        speech.PlyerBackend().speak("hello")


# ------------------------------------------------------------------------------------------ AndroidBackend (jnius)
import threading  # noqa: E402
import time  # noqa: E402


class _FakeTTS:
    """Stands in for android.speech.tts.TextToSpeech: not ready at first, speech takes time, can be stopped."""
    QUEUE_FLUSH = 0
    duration = 0.4
    not_ready_calls = 2
    made = []

    def __init__(self, ctx, listener=None):
        self.end, self.spoken, self.stops, self.rate, self.shut = 0.0, [], 0, None, False
        self.not_ready = type(self).not_ready_calls
        type(self).made.append(self)

    def setSpeechRate(self, r):
        self.rate = r

    def setLanguage(self, loc):
        pass

    def speak(self, text, mode, bundle, uid=None):
        if self.not_ready > 0:
            self.not_ready -= 1
            return -1
        self.spoken.append(text)
        self.end = time.monotonic() + type(self).duration
        return 0

    def isSpeaking(self):
        return time.monotonic() < self.end

    def stop(self):
        self.stops += 1
        self.end = 0.0

    def shutdown(self):
        self.shut = True


def _fake_android(monkeypatch, jni=True):
    _FakeTTS.made = []

    def autoclass(name):
        if not jni:
            raise RuntimeError("No JNIEnv available in Terminal")
        return {"android.speech.tts.TextToSpeech": _FakeTTS,
                "java.util.Locale": types.SimpleNamespace(forLanguageTag=lambda t: t)}[name]

    jnius = types.ModuleType("jnius")
    jnius.autoclass = autoclass
    plyer, platforms, android = (types.ModuleType(n) for n in ("plyer", "plyer.platforms", "plyer.platforms.android"))
    android.activity = "activity"
    plyer.platforms, platforms.android = platforms, android
    for name, mod in (("jnius", jnius), ("plyer", plyer), ("plyer.platforms", platforms),
                      ("plyer.platforms.android", android)):
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setattr(speech, "_is_android", lambda: True)
    monkeypatch.setattr(speech.AndroidBackend, "_java", None)


def test_android_backend_unavailable_without_jni_and_quiet(monkeypatch, capsys):
    _fake_android(monkeypatch, jni=False)
    assert speech.AndroidBackend().available() is False
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_android_backend_waits_for_the_end_of_speech_and_retries_until_ready(monkeypatch):
    _fake_android(monkeypatch)
    b = speech.AndroidBackend()
    assert b.available()
    t0 = time.monotonic()
    b.speak("hello world", rate=1.5)
    took = time.monotonic() - t0
    tts = _FakeTTS.made[0]
    assert tts.spoken == ["hello world"] and tts.rate == 1.5
    assert 0.35 < took < 2.5                                   # waited for isSpeaking() to turn False


def test_android_backend_stop_interrupts_at_once(monkeypatch):
    _fake_android(monkeypatch)
    monkeypatch.setattr(_FakeTTS, "duration", 30.0)             # would speak for 30 s
    b = speech.AndroidBackend()
    th = threading.Thread(target=b.speak, args=("a very long text",))
    th.start()
    time.sleep(0.5)
    t0 = time.monotonic()
    b.stop()
    th.join(timeout=3)
    assert not th.is_alive() and time.monotonic() - t0 < 1.0
    assert _FakeTTS.made[0].stops >= 1
    b.shutdown()
    assert _FakeTTS.made[0].shut


def test_android_is_preferred_over_plyer_on_android(monkeypatch):
    _fake_android(monkeypatch)
    monkeypatch.setattr(speech.TermuxBackend, "available", lambda self: False)
    assert speech.get_backend().name == "android"
