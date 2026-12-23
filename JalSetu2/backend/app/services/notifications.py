"""Extensible notification dispatcher for JalSetu2 alerts.

Currently provides honest in-app logging only. External channels (email/SMS)
are intentionally stubbed and reported as unconfigured rather than pretending
messages were delivered.
"""

import logging
import os

from app.models import Alert

logger = logging.getLogger(__name__)


def get_notification_providers() -> dict[str, str]:
    """Report which notification channels are actually configured."""
    return {
        "in_app": "active",
        "email": "configured" if os.getenv("SMTP_HOST") else "unconfigured",
        "sms": "configured" if os.getenv("SMS_PROVIDER_KEY") else "unconfigured",
    }


def dispatch_alert_notification(alert: Alert) -> dict:
    """Dispatch an alert notification honestly based on configured providers."""
    providers = get_notification_providers()
    logger.warning(
        "ALERT NOTIFICATION [in_app] type=%s severity=%s checkpoint=%s alert_id=%s: %s",
        alert.type,
        alert.severity,
        alert.checkpoint,
        alert.id,
        alert.message,
    )
    return {
        "alert_id": alert.id,
        "delivered_channels": ["in_app"],
        "skipped_channels": [
            name for name, state in providers.items() if state != "active" and name != "in_app"
        ],
        "note": (
            "Logged as in-app notification. Email/SMS providers are not configured; "
            "no external messages were sent."
        ),
    }
