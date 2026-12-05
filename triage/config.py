"""Constants shared across the pipeline."""

from datetime import date

from triage.paths import DATA_DIR

# "Today" for every date calculation, fixed so the demo is stable.
AS_OF = date(2026, 12, 5)

# Bump when a Grok prompt changes, so cached extractions and explanations are redone.
PROMPT_VERSION = "v1"

# Local store location (gitignored, inside data/).
CACHE_DIR = DATA_DIR / "cache"

SEVERITY_RANK = {"Minor": 1, "Moderate": 2, "Severe": 3, "Critical": 4}
URGENCY_RANK = {"Schedule": 1, "Prioritize": 2, "ASAP": 3, "Immediate": 4}
