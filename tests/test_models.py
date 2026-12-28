"""Quick check on a 30-customer instance: python -m unittest discover tests"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from model import read_orlib
from run import MODELS, run
from solvers import available_solvers


class SameOptimum(unittest.TestCase):
    def test_every_model_and_solver_finds_the_same_cost(self):
        inst = read_orlib(ROOT / "data" / "capa.txt", customers=30)
        with tempfile.TemporaryDirectory() as folder:
            for solver in available_solvers():
                for model in MODELS:
                    with self.subTest(solver=solver, model=model):
                        result = run(inst, model, solver, 60, Path(folder))
                        self.assertEqual(result["status"], "optimal")
                        self.assertAlmostEqual(result["cost"] / 489108.506, 1, delta=1e-4)
                        self.assertNotEqual(result["start_accepted"], "no")


if __name__ == "__main__":
    unittest.main()
