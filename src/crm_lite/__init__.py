"""crm-lite: lightweight CRM for small sales teams. Zero dependencies."""
from .funnel import FunnelResult, funnel_stats
from .io_csv import CsvError, export_csv, export_csv_file, import_csv, import_csv_file
from .models import PIPELINE, Customer, FollowUp, Stage
from .reminders import Reminder, format_reminders, generate_reminders
from .store import CRMStore
from .tiers import TierConfig, TierResult, TierRule, classify, tier_stats, value_score

__version__ = "0.1.0"

__all__ = [
    "PIPELINE",
    "CRMStore",
    "CsvError",
    "Customer",
    "FollowUp",
    "FunnelResult",
    "Reminder",
    "Stage",
    "TierConfig",
    "TierResult",
    "TierRule",
    "__version__",
    "classify",
    "export_csv",
    "export_csv_file",
    "format_reminders",
    "funnel_stats",
    "generate_reminders",
    "import_csv",
    "import_csv_file",
    "tier_stats",
    "value_score",
]
