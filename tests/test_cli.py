import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parents[1] / "cli"))

from group_parts import group_files
from render import render_segments
from transcribe import transcribe_audio
from transcrire import main


class TranscriptionToolsTest(unittest.TestCase):
    def test_whisper_options(self):
        whisper = Mock()
        model = whisper.WhisperModel.return_value
        model.transcribe.return_value = ([], SimpleNamespace(language="fr", language_probability=1, duration=0))
        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, {"faster_whisper": whisper}):
            for prompt in (None, "WebRTC, diarisation."):
                transcribe_audio("clip.wav", Path(directory) / "segments.json", initial_prompt=prompt)
                options = model.transcribe.call_args.kwargs
                self.assertIs(options["condition_on_previous_text"], False)
                self.assertEqual(options["initial_prompt"], prompt)

    def test_render_only_names_and_title(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            path = output / "segments.json"
            original = json.dumps({"segments": [
                {"start": 0, "end": 1, "speaker": "S1", "text": "Bonjour."},
                {"start": 1, "end": 2, "speaker": "Invité", "text": "Merci."},
            ]})
            path.write_text(original, encoding="utf-8")
            with patch("transcrire.collect_inputs") as collect, patch("transcrire.transcribe_audio") as transcribe:
                self.assertEqual(main(["--render-only", "-o", directory, "-t", "Entretien",
                                       "--names", '{"S1":"Animation"}']), 0)
                collect.assert_not_called()
                transcribe.assert_not_called()
            for ext in ("md", "csv", "srt", "txt"):
                text = (output / f"transcription.{ext}").read_text(encoding="utf-8")
                self.assertIn("Animation", text)
                self.assertIn("Invité", text)
            self.assertIn("# Transcription - Entretien", (output / "transcription.md").read_text(encoding="utf-8"))
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_render_only_groups_and_source(self):
        with tempfile.TemporaryDirectory() as directory:
            first, second = [Path(directory) / f"enregistrement-{i}" for i in (1, 2)]
            for folder in (first, second):
                folder.mkdir()
                (folder / "segments.json").write_text('{"segments":[]}', encoding="utf-8")
            render_segments(first / "segments.json", first, "transcription_clip", "Test", "média en ligne")
            md = first / "transcription_clip.md"
            original = md.read_text(encoding="utf-8")
            (first / "transcription_clip.txt").unlink()
            (second / "parts.json").write_text('[{"name":"extrait.wav"}]', encoding="utf-8")
            with patch("transcrire.subprocess.run") as run:
                self.assertEqual(main(["--render-only", "-o", directory]), 0)
                run.assert_not_called()
            self.assertTrue((first / "transcription_clip.txt").is_file())
            self.assertEqual(md.read_text(encoding="utf-8"), original)
            self.assertIn("extrait.wav", (second / "transcription_extrait.md").read_text(encoding="utf-8"))

    def test_render_only_missing_segments(self):
        with tempfile.TemporaryDirectory() as directory, patch("sys.stderr", new_callable=io.StringIO) as error:
            self.assertNotEqual(main(["--render-only", "-o", directory]), 0)
            self.assertIn("Aucun segments.json", error.getvalue())

    def test_prompt(self):
        group = {"id": 1, "start": "", "total_duration": 1,
                 "files": [{"path": "clip.wav", "start_source": "mtime"}]}
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("transcrire.group_files", return_value=[group]),
            patch("transcrire.media_description"),
            patch("transcrire.extract_audio"),
            patch("transcrire.transcribe_audio") as transcribe,
            patch("transcrire.render_segments"),
        ):
            prompt = "WebRTC, diarisation."
            self.assertEqual(main([__file__, "-o", directory, "--prompt", prompt]), 0)
            self.assertEqual(transcribe.call_args.kwargs["initial_prompt"], prompt)

    def test_group_parts_with_injected_durations(self):
        files = [
            "/tmp/20260917_120200_camera.mp4",
            "/tmp/20260917_120000_camera.mp4",
            "/tmp/20260917_121000_camera.mp4",
        ]
        values = {
            files[0]: ("2026-09-17T12:02:00+00:00", 60),
            files[1]: ("2026-09-17T12:00:00+00:00", 60),
            files[2]: ("2026-09-17T12:10:00+00:00", 60),
        }

        def fake_ffprobe(command, **kwargs):
            path = command[-1]
            return CompletedProcess(
                command,
                0,
                stdout=json.dumps({"format": {"duration": values[path][1]}}),
                stderr="",
            )

        with patch("group_parts.subprocess.run", side_effect=fake_ffprobe):
            groups = group_files(files, tolerance=120)
        self.assertEqual(len(groups), 2)
        self.assertEqual(len(groups[0]["files"]), 2)
        self.assertEqual(groups[0]["files"][1]["gap_before"], 60.0)
        self.assertEqual(groups[0]["files"][1]["offset"], 60.0)

    def test_render_formats_and_names(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            segments = output / "segments.json"
            segments.write_text(
                json.dumps(
                    {
                        "language": "fr",
                        "model": "medium",
                        "duration": 8,
                        "segments": [
                            {"start": 0, "end": 2.5, "speaker": "S1", "text": "Bonjour | équipe"},
                            {"start": 3, "end": 8, "speaker": "S2", "text": "À bientôt."},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (output / "parts.json").write_text(
                json.dumps(
                    [
                        {"name": "part-1.mp4", "offset": 0, "duration": 3},
                        {"name": "part-2.mp4", "offset": 3, "duration": 5, "gap_before": 0},
                    ]
                ),
                encoding="utf-8",
            )
            render_segments(segments, output, "transcription_test", "Test", "fichier test", {"S1": "Alice"})
            markdown = (output / "transcription_test.md").read_text(encoding="utf-8")
            csv = (output / "transcription_test.csv").read_text(encoding="utf-8")
            srt = (output / "transcription_test.srt").read_text(encoding="utf-8")
            self.assertIn("Alice", markdown)
            self.assertIn("Bonjour \\| équipe", markdown)
            self.assertIn("part-2.mp4", markdown)
            self.assertIn(";Alice;", csv)
            self.assertIn("00:00:00,000 --> 00:00:02,500", srt)


if __name__ == "__main__":
    unittest.main()
