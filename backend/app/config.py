"""All tunable values in one place.

The OWNER DECISION block holds product rules the owner may want to change and defend.
The settings block below it comes from environment variables so Docker and `make dev`
can point the services at each other.
"""
import os

# ---------------------------------------------------------------------------
# OWNER DECISION constants
# ---------------------------------------------------------------------------

# The energy transaction is counted per site-day of this IES profile (see services/transactions.py).
TRANSACTION_PROFILE = "INTERVAL"

# A delivery with fewer usable blocks than this is stored and graded but not counted:
# the unit of value is usable data, not any delivery.
MIN_COMPLETENESS_TO_COUNT = 0.80

# Default thresholds as % of contract demand; each site can override its own.
DEFAULT_WARN_PCT = 90.0
DEFAULT_BREACH_PCT = 100.0

# IS 15959 block load survey at 15 minutes; IST has no DST, so a day is always 96 blocks.
INTERVAL_MINUTES = 15
BLOCKS_PER_DAY = 96

# A block more than this many times the average of its neighbours (and above the warn
# threshold) is treated as a suspect reading rather than real demand.
SPIKE_FACTOR = 1.5

# Quality grade thresholds (see services/quality.grade).
GRADE_GOOD_MIN_COMPLETENESS = 0.95
GRADE_POOR_BELOW_COMPLETENESS = 0.80
GRADE_POOR_MIN_SUSPECT = 1

# Consent data scope requested at link time: this many days before and after linking.
CONSENT_WINDOW_DAYS = 90

# Billing period = calendar month in the site's timezone. Real DISCOM cycles can differ;
# change services/demand.billing_window if they do.

# ---------------------------------------------------------------------------
# Runtime settings (environment)
# ---------------------------------------------------------------------------

# Background sync is off so the demo stays deterministic; "Sync now" is always available.
SCHEDULER_ENABLED = os.getenv("SCHEDULER_ENABLED", "false").lower() == "true"
SCHEDULER_INTERVAL_MIN = 15

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./peakwatch.db")
BPP_URI = os.getenv("BPP_URI", "http://localhost:8401")          # where the (mock) provider lives
BAP_URI = os.getenv("BAP_URI", "http://localhost:8400/ies")      # where the provider sends callbacks
BAP_ID = "peakwatch.mock-bap.example"
NETWORK_ID = "peakwatch-mock-network"
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5400")
DISPLAY_TZ = "Asia/Kolkata"
