"""The long strategy list in prog/compareWildcardStrategySweep.py takes too long to run in the
test suite, so this only checks that the default list stays small."""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "lib"))

import strategies


def test_default_strategy_list_is_small_and_has_unique_names():
    names = [strategy.name for strategy in strategies.buildDefaultStrategies()]
    assert 1 < len(names) <= 20
    assert len(set(names)) == len(names)
    assert "baseline" in names
