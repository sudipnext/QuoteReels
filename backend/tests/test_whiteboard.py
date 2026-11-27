from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.api.v1.endpoints.studio import studio_generate
from app.core.settings import Settings
from app.domain.studio.schema import GenerateStudioRequest
from app.infrastructure.storage.local import StudioStorage
from app.services.audio.tts_service import Narration
from app.services.studio.generator import StudioProjectService
from app.services.studio.whiteboard import Board, _phase
from app.services.studio.whiteboard_story import Arrow, Drawing, read_storyboard, read_stroke, reveal_schedule


class WhiteboardStoryboardTests(unittest.TestCase):
    def test_original_strokes_support_curves_and_reject_invalid_commands(self):
        self.assertEqual(read_stroke("R 10 20 30 40")[-1], (10, 20))
        self.assertEqual(read_stroke("M 10 20 Q 50 80 90 20")[-1], (90, 20))
        self.assertEqual(read_stroke("Q 56 34 62 28 Q 68 22 62 16"), read_stroke("M 56 34 L 62 28 Q 68 22 62 16"))
        self.assertFalse(read_stroke("M 10 20 L 150 80"))
        self.assertFalse(read_stroke("M 10 20 A 50 80"))

    def test_reveals_follow_word_timing_and_skip_unspoken_arrows(self):
        text = "A solar panel sends power to the battery."
        starts = [0.15, 0.3, 0.55, 1.4, 1.65, 1.9, 2.2, 2.8]
        voice = Narration(Path("narration.wav"), 3.8, "Kokoro", [
            (at, at + 0.12, word) for at, word in zip(starts, text.split())
        ], offset=28)
        drawings, arrows = read_storyboard({
            "drawings": [
                {"label": "PV cell", "cue": "solar panel", "strokes": ["R 15 20 70 50"]},
                {"label": "Battery", "cue": "battery", "strokes": ["R 20 30 60 40"]},
            ],
            "arrows": [
                {"from": 0, "to": 1, "cue": "sends power"},
                {"from": 1, "to": 0, "cue": "returns power"},
            ],
        })
        nodes, links = reveal_schedule(text, voice, 5, 0.4, 24, drawings, arrows)
        self.assertAlmostEqual(nodes[0].base.start, 0.7)
        self.assertAlmostEqual(nodes[1].base.start, 3.2)
        self.assertEqual(len(links), 1)
        self.assertAlmostEqual(links[0][1].start, 1.8)
        self.assertEqual(reveal_schedule(text, voice, 5, 0.4, 24, drawings, [])[1], [])
        reverse = read_storyboard({
            "drawings": [{"label": "Battery"}, {"label": "Solar panel"}],
            "arrows": [{"from": 0, "to": 1, "cue": "sends power"}],
        })
        self.assertAlmostEqual(reveal_schedule(text, voice, 5, 0.4, 24, *reverse)[1][0][1].start, 1.8)

    def test_arrow_cue_can_match_inserted_words_without_losing_the_onset(self):
        text = "Steam rises from the glass into the cooler air."
        words = [(i * 0.3, i * 0.3 + 0.2, word) for i, word in enumerate(text.split())]
        voice = Narration(Path("narration.wav"), 3, "Kokoro", words)
        story = read_storyboard({
            "drawings": [{"label": "Glass"}, {"label": "Steam"}],
            "arrows": [{"from": 0, "to": 1, "cue": "rises into the air"}],
        })
        _, links = reveal_schedule(text, voice, 4, 0.45, 24, *story)
        self.assertEqual(len(links), 1)
        self.assertAlmostEqual(links[0][1].start, 0.75)

    def test_close_planned_pair_keeps_its_upward_direction(self):
        board = Board((360, 640), "Steam carries heat away", [
            Drawing("Glass", position=(40, 62)), Drawing("Steam", position=(62, 30)),
        ], [Arrow(0, 1, "rises")], 0)
        shaft = board.arrows[0][0].points
        self.assertGreater(shaft[0][1], shaft[-1][1])

    def test_later_strokes_build_the_same_drawing_at_spoken_cues(self):
        text = "The battery starts empty. Charge builds and the last bar fills."
        words = [(i * 0.45, i * 0.45 + 0.3, word) for i, word in enumerate(text.split())]
        voice = Narration(Path("narration.wav"), 5.5, "Kokoro", words)
        drawings, arrows = read_storyboard({"drawings": [{
            "label": "Battery", "cue": "battery", "strokes": ["R 18 33 60 34"],
            "details": [
                {"cue": "Charge builds", "strokes": ["R 24 39 12 22"]},
                {"cue": "last bar fills", "strokes": ["R 56 39 12 22"]},
                {"cue": "loses power", "strokes": ["M 18 20 L 78 20"]},
                {"cue": "starts empty", "strokes": ["R -1 1 2 3"]},
            ],
        }]})
        nodes, _ = reveal_schedule(text, voice, 6, 0.4, 24, drawings, arrows)
        first, second, unspoken = nodes[0].details
        self.assertAlmostEqual(first.start, 2.2)
        self.assertAlmostEqual(second.start, 4.0)
        self.assertIsNone(unspoken)
        board = Board((320, 568), "Charge builds", drawings, arrows, 0)
        windows = board.windows(nodes, [])

        def ink_at(time, detail):
            state = tuple(_phase(time, window.start, window.end) if window else 0 for window in windows)
            x, y = board.nodes[0].details[detail][0].points[0]
            return board.frame(state).getpixel((round(x), round(y)))

        self.assertNotEqual(ink_at(2, 0), ink_at(3, 0))
        self.assertEqual(ink_at(3, 1), ink_at(3.9, 1))
        self.assertNotEqual(ink_at(3.9, 1), ink_at(5.5, 1))
        self.assertEqual(ink_at(1, 2), ink_at(5.5, 2))


class WhiteboardPipelineTests(unittest.TestCase):
    def test_generation_with_no_mode_keeps_stock_default(self):
        self.assertEqual(GenerateStudioRequest(prompt="Explain energy.").video_mode, "stock")

    def test_whiteboard_uses_final_narration_timing_without_stock_lookup(self):
        script = {
            "title": "Energy in steps",
            "scenes": [
                {"overlay": "Start here", "visual_keywords": "sun, plant", "voiceover": "Start here.",
                 "whiteboard": {"drawings": [{"label": "Sun", "cue": "Start", "strokes": ["E 50 50 30 30"]}]}},
                {"overlay": "See the change", "visual_keywords": "plant, chart", "voiceover": "See the change."},
                {"overlay": "End card", "voiceover": ""},
            ],
        }
        with TemporaryDirectory() as temp:
            service = StudioProjectService(StudioStorage(Path(temp)), Settings(kokoro_model_dir="fake"))
            voices = [
                Narration(Path("narration.wav"), 3.0, "Kokoro", offset=0.0),
                Narration(Path("narration.wav"), 4.0, "Kokoro", offset=3.0),
            ]
            expected_duration = 8.0

            def render(_root, scenes, durations, width, height, *, storyboards, voices, opening):
                self.assertEqual((width, height), (1080, 1080))
                self.assertEqual([(scene.overlay, scene.visual_keywords) for scene in scenes], [
                    ("Start here", "sun, plant"), ("See the change", "plant, chart"),
                ])
                self.assertAlmostEqual(durations[0], 3 + 14 / 30)
                self.assertAlmostEqual(sum(durations), expected_duration)
                self.assertAlmostEqual(opening, 14 / 30)
                self.assertEqual(storyboards[0]["drawings"][0]["strokes"], ["E 50 50 30 30"])
                self.assertEqual(voices[1].offset, 3.0)
                return [
                    {"video_file": f"whiteboard_{index:02d}.mp4", "video_duration_sec": duration}
                    for index, duration in enumerate(durations, start=1)
                ]

            with (
                patch("app.services.studio.generator.Config.text_model_key", return_value="configured"),
                patch("app.services.studio.generator.generate_reel_script", return_value=script) as planner,
                patch("app.services.studio.generator.installed_voices", return_value={"af_heart": "Heart"}),
                patch("app.services.studio.generator.synthesize_continuous_narration", return_value=voices),
                patch("app.services.studio.generator.attach_stock", side_effect=AssertionError("stock must stay unused")),
                patch("app.services.studio.generator._render_whiteboard_clips", side_effect=render),
            ):
                for target, expected_duration in ((8, 8.0), (15, 7 + 14 / 30 + 0.65)):
                    with self.subTest(target=target):
                        response = studio_generate(GenerateStudioRequest(
                            prompt="Explain energy.", video_mode="whiteboard", format="square",
                            tone="auto", target_duration_sec=target,
                        ), service)
                        self.assertEqual(planner.call_args.kwargs["video_mode"], "whiteboard")
            project = service.load(response.project.id)
            self.assertEqual(project.meta["video_mode"], "whiteboard")
            self.assertEqual(len(project.scenes), 2)
            self.assertFalse(project.meta["warning"])
            self.assertEqual(project.scenes[1].video_file, "whiteboard_02.mp4")
            self.assertEqual(project.scenes[1].audio_offset_sec, 3.0)
            self.assertAlmostEqual(project.scenes[1].start_sec, 3 + 14 / 30)
            self.assertGreaterEqual(project.textLayers[0].start, 14 / 30)
