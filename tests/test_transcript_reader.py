# SPDX-License-Identifier: AGPL-3.0-only
from app.transcript_reader import read_transcript


def test_clean_reader_keeps_speaker_changes_and_precise_starts():
    text = ("Titel\n\nTranscribed with noScribe vers. 0.8\n\nAudio file: /private/original.wav\n\n"
            "(Language: German)\n\nS01: [00:00:01] Hallo. Noch da. Weiter.\n\nS02: Ja.")
    html = ('<p><a name="ts_1540_2500_S01">S01: <span>[00:00:01]</span> Hallo.</a>'
            '<a name="ts_9000_10000_S01"> Noch da.</a><a name="ts_30000_31000_S01"> Weiter.</a></p>'
            '<p><a name="ts_35000_37000_S02">S02: Ja.</a></p>')
    passages, details = read_transcript(text, html)
    assert [p.label for p in passages] == ["00:01", "00:30", "00:35"]
    assert [(c.text, c.start_ms) for c in passages[0].cues] == [("S01: Hallo.", 1540), ("Noch da.", 9000)]
    assert passages[-1].cues[0].text == "S02: Ja."
    assert "/private/original.wav" in details


def test_incomplete_bookmarks_fall_back_to_all_words_and_printed_times():
    passages, _ = read_transcript("Vorwort\n\n[01:02:03] Anfang [01:03:20] Ende",
                                  '<a name="ts_3723000_3725000_">Anfang</a>')
    assert [(p.label, p.cues[0].text) for p in passages] == [("", "Vorwort"), ("1:02:03", "Anfang"), ("1:03:20", "Ende")]


def test_legacy_text_keeps_spoken_header_words_and_has_no_invented_timestamps():
    passages, details = read_transcript("Audio file: Das ist mein Thema.\n\nZweiter Absatz.", "")
    assert not details
    assert all(p.start_ms is None for p in passages)
    assert [p.cues[0].text for p in passages] == ["Audio file: Das ist mein Thema.", "Zweiter Absatz."]
