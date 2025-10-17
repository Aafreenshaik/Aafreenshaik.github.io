import os
import uuid
from datetime import datetime, timedelta, date
from typing import List

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    send_from_directory,
)
from werkzeug.utils import secure_filename
from flask_login import (
    LoginManager,
    login_user,
    login_required,
    logout_user,
    current_user,
)

from config import Config
from database import get_session, init_db
from models import Student, Scholarship, Application, DocumentVerification, ReminderLog
from utils.document_verifier import allowed_file, verify_document

from apscheduler.schedulers.background import BackgroundScheduler


app = Flask(__name__, template_folder="templates", static_folder="static")
app.config.from_object(Config)

login_manager = LoginManager(app)
login_manager.login_view = "login"


@login_manager.user_loader
def load_user(user_id: str):
    db = get_session()
    return db.get(Student, int(user_id))


# Ensure uploads folder exists
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)


# ---------- Helpers ----------

def _unique_filename(original: str) -> str:
    base, ext = os.path.splitext(original)
    return f"{base}_{uuid.uuid4().hex}{ext}"


def _is_eligible(student: Student, scholarship: Scholarship) -> bool:
    if not student.verified:
        return False
    if student.marks_percentage is None:
        return False
    if student.marks_percentage < scholarship.min_percent:
        return False
    if scholarship.gender_restriction and student.gender:
        return student.gender.lower() == scholarship.gender_restriction.lower()
    if scholarship.gender_restriction and not student.gender:
        return False
    return True


# ---------- Routes ----------


@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        gender = request.form.get("gender") or None

        if not name or not email or not password:
            flash("Please fill out name, email, and password.", "danger")
            return redirect(url_for("signup"))

        db = get_session()
        existing = db.query(Student).filter_by(email=email).first()
        if existing:
            flash("Email already registered. Please log in.", "warning")
            return redirect(url_for("login"))

        student = Student(name=name, email=email, gender=gender)
        student.set_password(password)
        db.add(student)
        db.commit()

        login_user(student)
        flash("Account created. You can upload your certificates now.", "success")
        return redirect(url_for("dashboard"))

    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_session()
        user = db.query(Student).filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            flash("Logged in successfully.", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid credentials.", "danger")
        return redirect(url_for("login"))
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    db = get_session()

    # Refresh current user from DB for latest state
    student = db.get(Student, current_user.id)

    # Eligible scholarships
    scholarships = db.query(Scholarship).order_by(Scholarship.deadline.asc()).all()
    eligible = [s for s in scholarships if _is_eligible(student, s)]

    # Applications
    applications = (
        db.query(Application)
        .filter(Application.student_id == student.id)
        .all()
    )
    applied_ids = {a.scholarship_id for a in applications}

    # Reminders to display (only for scholarships still not applied)
    reminder_logs = (
        db.query(ReminderLog)
        .filter(ReminderLog.student_id == student.id)
        .all()
    )
    visible_reminders = [
        r for r in reminder_logs if r.scholarship_id not in applied_ids
    ]

    return render_template(
        "dashboard.html",
        student=student,
        eligible_scholarships=eligible,
        applications=applications,
        reminders=visible_reminders,
        all_scholarships=scholarships,
    )


@app.route("/upload/<doc_type>", methods=["POST"])
@login_required
def upload_document(doc_type: str):
    if doc_type not in {"tenth", "inter"}:
        flash("Invalid document type.", "danger")
        return redirect(url_for("dashboard"))

    if "file" not in request.files:
        flash("No file part.", "danger")
        return redirect(url_for("dashboard"))

    file = request.files["file"]
    if file.filename == "":
        flash("No selected file.", "danger")
        return redirect(url_for("dashboard"))

    if not allowed_file(file.filename):
        flash("Invalid file type. Allowed: PNG, JPG, JPEG, TIFF, PDF.", "danger")
        return redirect(url_for("dashboard"))

    filename = secure_filename(file.filename)
    filename = _unique_filename(filename)
    file_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    file.save(file_path)

    # Save file path on student and run verification
    db = get_session()
    student = db.get(Student, current_user.id)

    if doc_type == "tenth":
        student.tenth_doc = file_path
    else:
        student.inter_doc = file_path

    db.commit()

    # Run OCR + AI verification
    try:
        result = verify_document(file_path, student.name, doc_type)
    except Exception as exc:
        flash(f"Verification error: {exc}", "danger")
        return redirect(url_for("dashboard"))

    # Store verification record
    dv = DocumentVerification(
        student_id=student.id,
        doc_type=doc_type,
        valid=bool(result.get("valid", False)),
        name_match=bool(result.get("name_match", False)),
        extracted_name=result.get("extracted_name"),
        document_title=result.get("document_title"),
        board=result.get("board"),
        year=str(result.get("year")) if result.get("year") is not None else None,
        confidence=result.get("confidence"),
        notes=result.get("notes"),
        raw_text=result.get("raw_text"),
    )
    db.add(dv)

    # Update per-doc and overall verification flags
    verified = bool(result.get("verified", False))
    if doc_type == "tenth":
        student.tenth_verified = verified
    else:
        student.inter_verified = verified

    student.verified = bool(student.tenth_verified and student.inter_verified)

    db.commit()

    if verified:
        flash(f"{doc_type.title()} document verified successfully.", "success")
    else:
        flash(f"{doc_type.title()} document verification failed. Please recheck and try again.", "warning")

    return redirect(url_for("dashboard"))


@app.route("/marks", methods=["POST"])
@login_required
def update_marks():
    db = get_session()
    student = db.get(Student, current_user.id)

    if not student.verified:
        flash("You can submit marks only after both documents are verified.", "warning")
        return redirect(url_for("dashboard"))

    try:
        marks_val = float(request.form.get("marks_percentage", "").strip())
    except Exception:
        flash("Invalid marks percentage.", "danger")
        return redirect(url_for("dashboard"))

    if marks_val < 0 or marks_val > 100:
        flash("Marks percentage must be between 0 and 100.", "danger")
        return redirect(url_for("dashboard"))

    student.marks_percentage = marks_val
    db.commit()
    flash("Marks percentage saved.", "success")
    return redirect(url_for("dashboard"))


@app.route("/scholarships")
@login_required
def scholarships():
    db = get_session()
    scholarships = db.query(Scholarship).order_by(Scholarship.deadline.asc()).all()

    # Determine eligibility and application status for buttons rendering
    apps = db.query(Application).filter_by(student_id=current_user.id).all()
    applied_ids = {a.scholarship_id for a in apps}
    eligibility_map = {s.id: _is_eligible(current_user, s) for s in scholarships}

    return render_template(
        "scholarships.html",
        scholarships=scholarships,
        applied_ids=applied_ids,
        eligibility_map=eligibility_map,
    )


@app.route("/scholarship/<int:scholarship_id>")
@login_required
def scholarship_detail(scholarship_id: int):
    db = get_session()
    s = db.get(Scholarship, scholarship_id)
    if not s:
        flash("Scholarship not found.", "danger")
        return redirect(url_for("scholarships"))

    applied = (
        db.query(Application)
        .filter_by(student_id=current_user.id, scholarship_id=scholarship_id)
        .first()
        is not None
    )
    eligible = _is_eligible(current_user, s)

    return render_template(
        "scholarship_detail.html",
        scholarship=s,
        applied=applied,
        eligible=eligible,
    )


@app.route("/apply/<int:scholarship_id>", methods=["POST"])
@login_required
def apply_scholarship(scholarship_id: int):
    db = get_session()
    s = db.get(Scholarship, scholarship_id)
    if not s:
        flash("Scholarship not found.", "danger")
        return redirect(url_for("scholarships"))

    if not _is_eligible(current_user, s):
        flash("You are not eligible for this scholarship.", "warning")
        return redirect(url_for("scholarship_detail", scholarship_id=scholarship_id))

    existing = (
        db.query(Application)
        .filter_by(student_id=current_user.id, scholarship_id=scholarship_id)
        .first()
    )
    if existing:
        flash("You have already applied to this scholarship.", "info")
        return redirect(url_for("scholarship_detail", scholarship_id=scholarship_id))

    app_rec = Application(student_id=current_user.id, scholarship_id=scholarship_id)
    db.add(app_rec)
    db.commit()

    flash("Application submitted successfully!", "success")
    return redirect(url_for("scholarship_detail", scholarship_id=scholarship_id))


# ---------- Seeding & Reminders ----------


def _seed_scholarships():
    db = get_session()
    count = db.query(Scholarship).count()
    if count > 0:
        return

    today = date.today()
    records = [
        {
            "title": "Merit Scholarship",
            "description": "Merit Scholarship for high performing students.",
            "eligibility": "Verified docs",
            "deadline": today + timedelta(days=45),
            "benefit": "50% fee waiver",
            "min_percent": 85,
            "gender_restriction": None,
        },
        {
            "title": "Academic Excellence",
            "description": "Award for exceptional academic performance.",
            "eligibility": "Verified docs",
            "deadline": today + timedelta(days=60),
            "benefit": "₹25,000 award",
            "min_percent": 90,
            "gender_restriction": None,
        },
        {
            "title": "Sports Scholarship",
            "description": "For students with strong sports achievements.",
            "eligibility": "Verified docs",
            "deadline": today + timedelta(days=50),
            "benefit": "40% fee waiver",
            "min_percent": 60,
            "gender_restriction": None,
        },
        {
            "title": "Women in Tech",
            "description": "Encouraging women pursuing technology fields.",
            "eligibility": "Verified docs",
            "deadline": today + timedelta(days=70),
            "benefit": "₹30,000 grant",
            "min_percent": 70,
            "gender_restriction": "Female",
        },
        {
            "title": "Need-Based Aid",
            "description": "Support for students with financial need.",
            "eligibility": "Verified docs",
            "deadline": today + timedelta(days=90),
            "benefit": "50% fee waiver",
            "min_percent": 50,
            "gender_restriction": None,
        },
    ]

    for r in records:
        s = Scholarship(**r)
        db.add(s)
    db.commit()


scheduler = BackgroundScheduler(daemon=True)


def _check_and_log_reminders():
    db = get_session()
    students: List[Student] = db.query(Student).filter_by(verified=True).all()
    if not students:
        return

    scholarships = db.query(Scholarship).all()

    for student in students:
        # Get existing applications and reminders sets for quick lookup
        applied_ids = {
            a.scholarship_id for a in db.query(Application).filter_by(student_id=student.id)
        }
        reminded_ids = {
            r.scholarship_id for r in db.query(ReminderLog).filter_by(student_id=student.id)
        }

        for s in scholarships:
            if s.id in applied_ids:
                continue
            if not _is_eligible(student, s):
                continue
            if s.id in reminded_ids:
                continue

            # Log reminder and print to console
            reminder = ReminderLog(student_id=student.id, scholarship_id=s.id)
            db.add(reminder)
            try:
                db.commit()
            except Exception:
                db.rollback()
                continue

            print(
                f"[REMINDER] Student {student.email} is eligible for '{s.title}' but hasn't applied yet. Deadline: {s.deadline}"
            )


# Start scheduler safely (avoid double-start in reloader)
if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
    scheduler.add_job(_check_and_log_reminders, "interval", minutes=5, id="eligibility_reminders", replace_existing=True)
    scheduler.start()


# Initialize DB and seed on first import
init_db()
_seed_scholarships()


# ---------- Template helpers ----------

@app.template_filter("datefmt")
def datefmt(value: date, fmt: str = "%d %b %Y"):
    if not value:
        return ""
    return value.strftime(fmt)


if __name__ == "__main__":
    app.run(debug=True)
