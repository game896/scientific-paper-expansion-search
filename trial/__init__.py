"""The trial: does following journals reach their latest issue?

Starts from the papers one journal published in START_YEAR, then replays the collection half a year at a time
up to today, growing only through new journal issues (no conference talks, no references). Everything goes
to its own database in data-proba/, and every step is written to data-proba/trial.json for the Trial page.
"""

import os
from pathlib import Path

TRIAL_DIR = Path(os.environ.get("TRIAL_DIR", "data-proba"))  # TRIAL_DIR only for tests
LOG_NAME = "trial.json"  # next to the trial's state.json
START_JOURNAL_ID = "S35223124"  # Psychological Review (OpenAlex); most of its papers have an abstract there
START_JOURNAL_NAME = "Psychological Review"
START_YEAR = 2020
