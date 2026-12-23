import logging
import os
from pathlib import Path

import firebase_admin
from firebase_admin import credentials, db

logger = logging.getLogger(__name__)

# Firebase service account file (override in production via FIREBASE_CREDENTIALS_PATH)
BASE_DIR = Path(__file__).resolve().parent.parent
CREDENTIALS_PATH = Path(
    os.getenv("FIREBASE_CREDENTIALS_PATH", str(BASE_DIR / "firebase-service-account.json"))
)

# Firebase Realtime Database URL (override via FIREBASE_DATABASE_URL)
DATABASE_URL = os.getenv(
    "FIREBASE_DATABASE_URL",
    "https://jalsetu-b1189-default-rtdb.asia-southeast1.firebasedatabase.app",
)


def initialize_firebase():
    """Initialize Firebase Admin SDK only once."""
    if not firebase_admin._apps:
        if not CREDENTIALS_PATH.exists():
            raise FileNotFoundError(
                "Firebase service account credentials file is missing."
            )

        credential = credentials.Certificate(str(CREDENTIALS_PATH))

        firebase_admin.initialize_app(
            credential,
            {"databaseURL": DATABASE_URL},
        )
        logger.info("Firebase Admin SDK initialized successfully.")

    return db.reference("/")


def get_firebase_reference(path: str = "devices"):
    """Initialize Firebase if needed and return a Realtime Database reference."""
    initialize_firebase()
    return db.reference(path)


def get_firebase_data(path: str = "devices"):
    """Retrieve sensor data from Firebase."""
    reference = get_firebase_reference(path)
    return reference.get()
