
import firebase_admin
from firebase_admin import credentials, db
from pathlib import Path

# Firebase service account file
BASE_DIR = Path(__file__).resolve().parent.parent
CREDENTIALS_PATH = BASE_DIR / "firebase-service-account.json"

# Your Firebase Realtime Database URL
DATABASE_URL = (
    "https://jalsetu-b1189-default-rtdb.asia-southeast1.firebasedatabase.app"
)


def initialize_firebase():
    """Initialize Firebase Admin SDK only once."""

    if not firebase_admin._apps:
        if not CREDENTIALS_PATH.exists():
            raise FileNotFoundError(
                f"Firebase credentials not found: {CREDENTIALS_PATH}"
            )

        credential = credentials.Certificate(str(CREDENTIALS_PATH))

        firebase_admin.initialize_app(
            credential,
            {"databaseURL": DATABASE_URL}
        )

    return db.reference("/")


def get_firebase_data(path="devices"):
    """Retrieve sensor data from Firebase."""

    reference = db.reference(path)
    return reference.get()
