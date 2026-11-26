import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from app.core.settings import Settings
from app.domain.studio.schema import FramingModel, SceneModel, StudioProjectModel
from app.infrastructure.ffmpeg.runner import run_ffmpeg
from app.infrastructure.storage.local import StudioStorage
from app.services.audio.tts_service import Narration, split_continuous_narration
from app.services.script.local_script import script_from_text
from app.services.studio.captions import scene_captions
from app.services.studio.exporter import export_studio_mp4
from app.services.studio.generator import _reuse_matching_clips


class StudioScriptTests(unittest.TestCase):
    def test_continuous_narration_keeps_scene_offsets_and_model_words(self):
        sentences = ["Don't rush.", "The view will wait."]
        tokens = [
            (0.08, 0.12, "Do"), (0.12, 0.25, "n't"), (0.27, 0.56, "rush"),
            (0.81, 0.89, "The"), (0.91, 1.15, "view"), (1.18, 1.31, "will"), (1.33, 1.62, "wait"),
        ]
        first, second = split_continuous_narration(sentences, Path("narration.wav"), 1.7, tokens, 30)
        self.assertEqual(first.path, second.path)
        self.assertEqual(first.offset, 0.0)
        self.assertEqual(second.offset, first.duration)
        self.assertAlmostEqual(first.words[0][1], 0.25)
        self.assertAlmostEqual(second.words[0][0] + second.offset, 0.81)
        self.assertAlmostEqual(first.duration + second.duration, 1.7)

    def test_plain_script_keeps_all_words(self):
        script = "The first climb felt impossible.\nTake one step. Then take the next."
        scenes = script_from_text(script)["scenes"]
        self.assertEqual(" ".join(scene["voiceover"] for scene in scenes), " ".join(script.split()))

    def test_caption_cues_use_word_timestamps(self):
        words = ["Start", "where", "you", "are.", "Make", "room", "for", "the", "next", "step."]
        boundaries = [(index * 0.25 + 0.2, index * 0.25 + 0.38, word) for index, word in enumerate(words)]
        voice = Narration(Path("voice.mp3"), 2.8, "Edge", boundaries)
        scene = SceneModel(id="s1", voiceover=" ".join(words), start_sec=4, duration_sec=3)
        cues = scene_captions(scene, voice, 1080, 1920)
        self.assertEqual(len(cues), 2)
        self.assertAlmostEqual(cues[0].start, 4.2)
        self.assertAlmostEqual(cues[0].end, 5.2)
        self.assertAlmostEqual(cues[1].start, cues[0].end)
        self.assertLessEqual(cues[-1].end, 7)
        self.assertEqual(" ".join(" ".join(cue.text.split()) for cue in cues), " ".join(words))

    def test_stock_outage_reuses_only_a_matching_shot(self):
        scenes = [
            SceneModel(id="a", visual_keywords="mountain path", duration_sec=2),
            SceneModel(id="b", visual_keywords="mountain path", duration_sec=2),
            SceneModel(id="c", visual_keywords="coffee", duration_sec=2),
        ]
        first = {"video_file": "stock.mp4", "video_duration_sec": 10}
        original, reused, missing = _reuse_matching_clips(scenes, [first, {}, {}])
        self.assertEqual(original, first)
        self.assertEqual(reused["video_file"], original["video_file"])
        self.assertGreater(reused["trim_start_sec"], 0)
        self.assertEqual(missing, {})


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class StudioExportTests(unittest.TestCase):
    def test_export_delays_narration_and_plays_the_selected_part_of_the_source(self):
        with TemporaryDirectory() as temp:
            storage = StudioStorage(Path(temp))
            root = storage.project_dir("audio")
            root.mkdir()
            run_ffmpeg([
                "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono:d=1",
                "-f", "lavfi", "-i", "sine=f=440:r=24000:d=1",
                "-filter_complex", "concat=n=2:v=0:a=1", str(root / "voice.wav"),
            ])
            project = StudioProjectModel(id="audio", width=180, height=320, fps=30, scenes=[
                SceneModel(id="s1", duration_sec=1.0, audio_file="voice.wav", audio_offset_sec=1.0,
                           audio_delay_sec=0.4, tts_duration_sec=0.6, transition="cut"),
            ])
            path = export_studio_mp4(project, storage, Settings(studio_export_threads=2))
            audio = np.frombuffer(subprocess.check_output([
                "ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-",
            ]), dtype=np.int16)
            self.assertLess(int(np.abs(audio[100:2800]).max()), 12)
            self.assertGreater(int(np.abs(audio[3800:5200]).max()), 500)

    def test_fill_fit_and_silent_scene_keep_geometry_and_audio_alignment(self):
        with TemporaryDirectory() as temp:
            storage = StudioStorage(Path(temp))
            root = storage.project_dir("test")
            root.mkdir()
            dest = root / "source.mp4"
            run_ffmpeg([
                "-f", "lavfi", "-i", "color=red:size=640x360:rate=12:duration=1",
                "-vf", "drawbox=x=320:y=0:w=320:h=360:color=blue:t=fill",
                "-c:v", "libx264", str(dest),
            ])
            run_ffmpeg([
                "-f", "lavfi", "-i", "sine=frequency=960:sample_rate=48000:duration=0.4",
                str(root / "voice.wav"),
            ])
            project = StudioProjectModel(id="test", width=180, height=320, fps=12, scenes=[
                SceneModel(id="left", duration_sec=1, video_file=dest.name, framing=FramingModel(x=0), transition="cut"),
                SceneModel(id="fit", start_sec=1, duration_sec=1, video_file=dest.name, audio_file="voice.wav",
                           framing=FramingModel(mode="fit"), transition="cut"),
                SceneModel(id="right", start_sec=2, duration_sec=1, video_file=dest.name,
                           framing=FramingModel(x=1), transition="cut"),
            ])
            output = export_studio_mp4(project, storage, Settings(studio_export_threads=2))
            metadata = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                "stream=width,height,sample_aspect_ratio", "-of", "json", str(output),
            ]))["streams"][0]
            self.assertEqual((metadata["width"], metadata["height"], metadata["sample_aspect_ratio"]), (180, 320, "1:1"))

            def frame(time):
                return np.frombuffer(subprocess.check_output([
                    "ffmpeg", "-v", "error", "-ss", str(time), "-i", str(output), "-frames:v", "1",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-threads", "1", "-",
                ]), dtype=np.uint8).reshape(320, 180, 3)

            left, fit, right = (frame(t) for t in (0.25, 1.25, 2.25))
            self.assertGreater(int(left[160, 90, 0]), 200)
            self.assertGreater(int(right[160, 90, 2]), 200)
            self.assertTrue((fit[30, 90] < 45).all())
            self.assertGreater(int(fit[160, 20, 0]), 200)
            self.assertGreater(int(fit[160, 160, 2]), 200)

            audio = np.frombuffer(subprocess.check_output([
                "ffmpeg", "-v", "error", "-i", str(output), "-vn", "-ac", "1", "-ar", "8000",
                "-f", "s16le", "-",
            ]), dtype=np.int16)
            self.assertLess(int(np.abs(audio[2000:6000]).max()), 10)
            self.assertGreater(int(np.abs(audio[8800:10400]).max()), 250)
            self.assertLess(int(np.abs(audio[12000:14400]).max()), 15)
