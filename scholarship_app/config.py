import os
from datetime import timedelta
from dotenv import load_dotenv

# Load environment variables from a .env file if present
load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

    # Database (SQLite by default)
    SQLALCHEMY_URL = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{os.path.join(BASE_DIR, 'scholarship.db')}",
    )

    # Uploads
    UPLOAD_FOLDER = os.getenv(
        "UPLOAD_FOLDER", os.path.join(BASE_DIR, "uploads")
    )
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB

    # Allowed file extensions
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "tiff", "tif", "pdf"}

    # Session / security
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # Optional: Poppler path for pdf2image (leave blank to use system PATH)
    POPPLER_PATH = os.getenv("POPPLER_PATH", "")
