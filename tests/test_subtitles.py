"""Pruebas de subtítulos: frases cortas, sincronía con el audio real y SRT."""
from __future__ import annotations

from types import SimpleNamespace

from shorts.subtitles import active_cue, build_cues, format_srt_time, split_caption_chunks, write_srt


def test_split_chunks_respects_limits_and_words():
    text = "¿Sabías que en Venus un día dura más que un año? Parece increíble, pero es verdad."
    chunks = split_caption_chunks(text, max_chars=26, max_words=4)
    assert chunks
    assert " ".join(chunks) == text
    for chunk in chunks:
        assert len(chunk) <= 26 or len(chunk.split()) == 1
        assert len(chunk.split()) <= 4
    assert any(c.endswith("?") for c in chunks)
    assert "¿Sabías que en Venus" in chunks


def test_split_does_not_split_words_with_accents():
    text = "La atmósfera de Venus atrapa el calor como un invernadero gigantesco."
    chunks = split_caption_chunks(text)
    original = text.split()
    rebuilt = " ".join(chunks).split()
    assert rebuilt == original
    assert all(len(c) <= 26 for c in chunks)


def test_build_cues_uses_real_audio_window():
    scenes = [
        SimpleNamespace(index=0, text="¿Sabías que en Venus un día dura más que un año?", audio_start=0.45, audio_end=4.05),
        SimpleNamespace(index=1, text="Venus gira muy despacio sobre sí mismo.", audio_start=4.50, audio_end=7.10),
    ]
    cues = build_cues(scenes)
    assert [c.index for c in cues] == list(range(1, len(cues) + 1))
    first_scene = [c for c in cues if c.scene_index == 0]
    second_scene = [c for c in cues if c.scene_index == 1]
    assert first_scene[0].start == 0.45
    assert first_scene[-1].end == 4.05
    assert second_scene[0].start == 4.50
    assert second_scene[-1].end == 7.10
    # Dentro de cada escena los subtítulos son contiguos y no se solapan.
    for group in (first_scene, second_scene):
        for a, b in zip(group, group[1:]):
            assert a.end == b.start
        assert all(c.duration > 0 for c in group)
    # La duración total de los subtítulos es exactamente la voz real, no una estimación.
    total = sum(c.duration for c in cues)
    assert abs(total - ((4.05 - 0.45) + (7.10 - 4.50))) < 0.01
    assert active_cue(cues, 0.10) is None
    assert active_cue(cues, 0.50) is first_scene[0]
    assert active_cue(cues, 7.20) is None


def test_write_srt_format(tmp_path):
    scenes = [SimpleNamespace(index=0, text="Hola mundo. Esto es una prueba.", audio_start=0.5, audio_end=3.5)]
    cues = build_cues(scenes)
    assert format_srt_time(3661.5) == "01:01:01,500"
    path = write_srt(cues, tmp_path / "subs" / "subtitles.srt")
    text = path.read_text(encoding="utf-8")
    assert "00:00:00,500 --> " in text
    assert "\n\n" in text
    assert "Hola mundo." in text
