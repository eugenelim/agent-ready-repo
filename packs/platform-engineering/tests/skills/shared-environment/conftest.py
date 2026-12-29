"""Put this skill's scripts on `sys.path` for the suite.

The scripts import their siblings by bare name, so loading them under unique
names would give the tests a second copy that the scripts never use. This suite
runs in its own pytest process, which keeps those bare names from colliding
with another skill's modules; `test_harvest_parity.py` checks where they load from.
"""

import sys
from pathlib import Path

SCRIPTS = (
    Path(__file__).resolve().parents[3] / ".apm" / "skills" / "shared-environment" / "scripts"
)
sys.path.insert(0, str(SCRIPTS))
