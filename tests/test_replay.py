import json
from pathlib import Path
import re
import tempfile
import unittest

from simulation import Config, Simulation
from simulation.replay import export_replay


class ReplayTests(unittest.TestCase):
    def test_replay_embeds_actual_frames_and_all_assets(self):
        sim = Simulation(Config(humans=8, zombies=2, max_ticks=3))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "replay.html"
            export_replay(sim, path)
            html = path.read_text(encoding="utf-8")
        match = re.search(r"window\.SIMULATION_REPLAY=(.*?);</script>", html)
        self.assertIsNotNone(match)
        data = json.loads(match[1])
        self.assertEqual(len(data["frames"]), 4)
        self.assertEqual(data["frames"][0]["counts"]["human"], 8)
        self.assertEqual(data["frames"][-1]["counts"], sim.counts())
        self.assertEqual(data["frames"][-1]["status"], "time_limit")
        self.assertNotIn('<script src=', html)
        self.assertNotIn('<link rel="stylesheet"', html)
        self.assertIn("function drawWorld", html)

    def test_already_terminal_run_exports_single_frame(self):
        sim = Simulation(Config(zombies=0))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "replay.html"
            export_replay(sim, path)
            data = json.loads(re.search(r"window\.SIMULATION_REPLAY=(.*?);</script>", path.read_text())[1])
        self.assertEqual(len(data["frames"]), 1)
        self.assertEqual(data["frames"][0]["status"], "contained")


if __name__ == "__main__":
    unittest.main()
