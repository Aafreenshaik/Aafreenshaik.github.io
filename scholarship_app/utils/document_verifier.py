import io
import json
import os
import re
from typing import Dict, Tuple

from PIL import Image
from pdf2image import convert_from_path
import pytesseract

from langchain_google_genai import ChatGoogleGenerativeAI

from config import Config


STRICT_PROMPT = (
    "You are an assistant that inspects OCR text extracted from a student's certificate (Class X or Intermediate).\n\n"
    "1) From the OCR_TEXT provided, extract these fields if present:\n"
    "   - name_on_doc\n"
    "   - document_title (e.g., \"Marksheet - Class X\", \"Intermediate Marks\", \"10th Certificate\", \"Intermediate Certificate\", etc.)\n"
    "   - board (e.g., \"CBSE\", \"State Board\")\n"
    "   - year (if visible)\n\n"
    "2) Compare extracted name_on_doc with the CLAIMED_NAME provided by the user.\n"
    "   - Ignore case and extra spaces.\n"
    "   - Return name_match: true only if both match exactly after normalization.\n\n"
    "3) Verification rules (STRICT):\n"
    "   - Only set \"valid\": true if name_match is true AND the document_title clearly indicates that this is the correct certificate (10th or Intermediate).\n"
    "   - If either fails or uncertain, set \"valid\": false.\n"
    "   - Confidence must be \"high\" only when both name and certificate type clearly match. Otherwise \"medium\" or \"low\".\n\n"
    "4) Output JSON ONLY in this schema:\n"
    "{\n"
    "  \"valid\": true|false,\n"
    "  \"extracted_name\": \"<string or null>\",\n"
    "  \"name_match\": true|false,\n"
    "  \"document_title\": \"<string or null>\",\n"
    "  \"board\": \"<string or null>\",\n"
    "  \"year\": \"<string or null>\",\n"
    "  \"confidence\": \"low|medium|high\",\n"
    "  \"notes\": \"<short explanation>\"\n"
    "}\n"
)


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS


def _document_title_matches_expected(title: str, expected_doc_type: str) -> bool:
    if not title:
        return False
    t = title.lower()
    if expected_doc_type == "tenth":
        keywords = ["10th", "class x", "tenth", "x board", "10", "matric"]
    else:  # "inter"
        keywords = ["intermediate", "class xii", "12th", "xii", "inter"]
    return any(k in t for k in keywords)


def ocr_extract_text(file_path: str) -> str:
    ext = os.path.splitext(file_path)[1].lower()
    text_chunks = []

    if ext == ".pdf":
        images = convert_from_path(
            file_path,
            poppler_path=Config.POPPLER_PATH or None,
        )
        for img in images:
            text_chunks.append(pytesseract.image_to_string(img))
    else:
        # For images (png/jpg/jpeg/tiff)
        with Image.open(file_path) as img:
            text_chunks.append(pytesseract.image_to_string(img))

    return "\n".join(text_chunks)


def _extract_json(text: str) -> Dict:
    # Try to extract the first JSON object found in the text
    try:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise ValueError("No JSON found in model response")
        return json.loads(match.group(0))
    except Exception as exc:
        raise ValueError(f"JSON parse error: {exc}")


def verify_document(file_path: str, claimed_name: str, expected_doc_type: str) -> Dict:
    """
    expected_doc_type: "tenth" or "inter"
    Returns a dict including the parsed fields and a computed 'verified' boolean.
    If Gemini JSON parsing fails, returns valid=False and includes raw OCR text in 'notes'.
    """
    ocr_text = ocr_extract_text(file_path)

    prompt = (
        f"{STRICT_PROMPT}\n\n"
        f"CLAIMED_NAME: {claimed_name}\n"
        f"EXPECTED_DOCUMENT_TYPE: {expected_doc_type}\n\n"
        f"OCR_TEXT:\n{ocr_text}\n"
    )

    result: Dict
    raw_response = ""

    try:
        llm = ChatGoogleGenerativeAI(model="gemini-pro", google_api_key=Config.GEMINI_API_KEY)
        response = llm.invoke(prompt)
        # response may be an AIMessage with .content
        raw_response = getattr(response, "content", str(response))
        data = _extract_json(raw_response)
    except Exception as exc:
        # Mark invalid and store raw OCR text in notes per spec
        return {
            "valid": False,
            "extracted_name": None,
            "name_match": False,
            "document_title": None,
            "board": None,
            "year": None,
            "confidence": "low",
            "notes": ocr_text,
            "raw_text": ocr_text,
            "verified": False,
        }

    # Compute additional checks
    model_valid = bool(data.get("valid", False))
    name_match = bool(data.get("name_match", False))
    document_title = (data.get("document_title") or "")

    title_matches = _document_title_matches_expected(document_title, expected_doc_type)

    verified = bool(model_valid and name_match and title_matches)

    # Normalize and pass-through
    return {
        "valid": bool(data.get("valid", False)),
        "extracted_name": data.get("extracted_name"),
        "name_match": name_match,
        "document_title": data.get("document_title"),
        "board": data.get("board"),
        "year": data.get("year"),
        "confidence": data.get("confidence", "low"),
        "notes": data.get("notes", ""),
        "raw_text": ocr_text,
        "verified": verified,
        "raw_response": raw_response,
    }
