"""Offline checks for the two edits, with no voice device, footage or encoder."""
from contextlib import nullcontext
from fractions import Fraction
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch

from . import feature, voice_tracks


class FeatureTests(unittest.TestCase):
    def test_consecutive_segments_keep_absolute_sample_boundaries(self):
        self.assertEqual((feature.FPS, feature.RATE), (4, 22050))
        cursor = total = 0
        head = round(feature.START * 22050)
        for length in (3, 3, 5, 6, 7, 9, 11):
            end = cursor + length
            pcm = b"\x21\x43" * 3210
            chunk = feature.audio_chunk(pcm, cursor, end)
            self.assertEqual(chunk[:2*head], bytes(2*head))
            self.assertEqual(chunk[2*head:2*head+len(pcm)], pcm)
            self.assertFalse(any(chunk[2*head+len(pcm):]))
            total += len(chunk)
            self.assertEqual(total, 2 * round(Fraction(end * 22050, 4)))
            cursor = end

    def test_subtitles_fit_voice_and_keep_every_word(self):
        text = ("Primeiro, confira as duas versões. A estrutura do código muda enquanto "
                "os agentes trabalham e as equipes verificam os resultados da primeira "
                "entrega. É possível comparar as duas abordagens?")
        cues = list(feature.cues(text, 59.8, 7.65))
        self.assertGreaterEqual(len(cues), 4)
        cursor, words = 59.8, []
        for start, end, block in cues:
            self.assertAlmostEqual(start, cursor)
            self.assertGreater(end, start)
            self.assertLessEqual(len(block.splitlines()), 2)
            self.assertTrue(all(len(line) <= 42 for line in block.splitlines()))
            words.extend(block.split())
            cursor = end
        self.assertEqual(words, text.split())
        self.assertAlmostEqual(cursor, 59.8 + 7.65)

    def test_millisecond_rollover(self):
        for seconds, timestamp in [(0, "00:00:00,000"), (59.9994, "00:00:59,999"),
                                   (59.9996, "00:01:00,000"), (3599.9996, "01:00:00,000"),
                                   (3600.051, "01:00:00,051")]:
            self.assertEqual(feature.timestamp(seconds), timestamp)

    def test_chapter_escaping_and_srt_numbering(self):
        files = {}
        def capture(path, mode, encoding):
            self.assertEqual((mode, encoding), ("w", "utf8"))
            files[path.name] = StringIO()
            return nullcontext(files[path.name])

        with patch.object(Path, "open", capture):
            feature.metadata(Path("mock"), "pt", [(0, r"Ação #1; A=B\C"), (15, "Fim")],
                             [(0.32, 1, "Olá!"), (1.4, 3.75, "Até\nmais.")], 20)
        chapters = files["chapters-pt.txt"].getvalue()
        self.assertTrue(chapters.startswith(";FFMETADATA1\n"))
        self.assertEqual(chapters.count("[CHAPTER]"), 2)
        self.assertIn("TIMEBASE=1/4\nSTART=0\nEND=15\n", chapters)
        self.assertIn(r"title=Ação \#1\; A\=B\\C", chapters)
        self.assertIn("START=15\nEND=20\ntitle=Fim", chapters)
        self.assertEqual(files["subtitles-pt.srt"].getvalue(),
                         "1\n00:00:00,320 --> 00:00:01,000\nOlá!\n\n"
                         "2\n00:00:01,400 --> 00:00:03,750\nAté\nmais.\n\n")

    def test_mux_selects_default_audio_and_optional_captions(self):
        folder = Path("mock")
        for language, tracks in [("pt", [("pt", "por"), ("en", "eng")]), ("en", [("en", "eng")])]:
            target = folder / (language + ".mp4")
            with patch.object(feature.subprocess, "run") as run, patch.object(Path, "replace") as replace:
                feature.mux(folder, language, target)
            args = run.call_args.args[0]
            self.assertTrue(run.call_args.kwargs["check"])
            replace.assert_called_once_with(target)
            def options(flag):
                return [args[i+1] for i, word in enumerate(args) if word == flag]

            inputs = [Path(path).name for path in options("-i")]
            self.assertEqual(inputs[0], f"cut-{language}.mp4")
            self.assertEqual(inputs[-1], f"chapters-{language}.txt")
            self.assertEqual(options("-map_chapters"), [str(len(inputs)-1)])
            self.assertEqual(options("-map_metadata"), [str(len(inputs)-1)])
            mapped = ["0:v:0"]
            for kind, prefix, ext in [("a", "narration", "wav"), ("s", "subtitles", "srt")]:
                for index, (lang, iso) in enumerate(tracks):
                    position = inputs.index(f"{prefix}-{lang}.{ext}")
                    mapped.append(f"{position}:{kind}:0")
                    self.assertIn("language=" + iso, options(f"-metadata:s:{kind}:{index}"))
                    expected = "default" if kind == "a" and index == 0 else "0"
                    self.assertEqual(options(f"-disposition:{kind}:{index}"), [expected])
            self.assertEqual(options("-map"), mapped)

    def test_voice_preparation_preserves_numbers_and_language(self):
        self.assertEqual(voice_tracks._spoken("GPT-6.1", "pt"), "gê pê tê seis ponto um")
        self.assertEqual(voice_tracks._spoken("GPT-6.1", "en"), "G P T six point one")
        self.assertEqual(voice_tracks._spoken("2 imagens e US$ 0,01", "pt"), "duas imagens e um centavo")
        self.assertEqual(voice_tracks._spoken("$1.05", "en"), "one dollar and five cents")
        self.assertIn("1256788", voice_tracks._spoken("1.256.788 tokens", "pt"))
        self.assertIn("1256788", voice_tracks._spoken("1,256,788 tokens", "en"))
