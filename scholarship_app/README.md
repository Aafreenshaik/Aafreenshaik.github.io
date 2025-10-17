# scholarship_app

A Flask web application for managing student scholarships with AI-assisted document verification.

## Features
- Student signup/login with hashed passwords
- Upload and verify 10th and Intermediate certificates via OCR (pdf2image + pytesseract) and Gemini (LangChain)
- Enter marks after both certificates are verified
- Scholarship listing, eligibility checks, and single-click apply
- Reminder system that logs and surfaces notices for eligible students who haven't applied yet

## Setup

1) Create and activate a virtual environment (recommended)

```bash
python3 -m venv .venv
source .venv/bin/activate
```

2) Install dependencies

```bash
pip install -r requirements.txt
```

3) Install system dependencies

- Tesseract OCR
- Poppler utilities (for converting PDFs to images)

On Ubuntu/Debian-like systems:

```bash
sudo apt-get update
sudo apt-get install -y tesseract-ocr poppler-utils
```

4) Create a `.env` file

Copy `.env.example` to `.env` and fill in your secrets:

```
SECRET_KEY=<your_secret_key>
GEMINI_API_KEY=<your_gemini_api_key>
# Optionally, set POPPLER_PATH if `pdf2image` cannot find poppler
# POPPLER_PATH=/usr/local/bin
```

5) Run the app

```bash
flask --app scholarship_app.app --debug run
```

The app will create a local SQLite database on first run and seed default scholarships.

## Notes on AI Verification
AI verification is heuristic and may not be 100% accurate. Always double-check results. If Gemini response parsing fails, the system marks the document as unverified and stores the raw OCR text for review in notes.
