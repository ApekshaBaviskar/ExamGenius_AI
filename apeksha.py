
import json
import os
import uuid
import sqlite3
import traceback

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from werkzeug.utils import secure_filename
from functools import wraps

from database.db import get_db_connection, create_tables


# ==========================================
# FLASK APPLICATION CONFIGURATION
# ==========================================

app = Flask(__name__)

app.secret_key = "change-this-to-a-random-secret-key"

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

UPLOAD_FOLDER = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "uploads",
    "questions"
)

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ==========================================
# JSON TEMPLATE FILTER
# ==========================================

@app.template_filter("from_json")
def from_json(value):

    try:
        return json.loads(value) if value else []

    except (ValueError, TypeError):
        return []


# ==========================================
# LOGIN PROTECTION
# ==========================================

def login_required(f):

    @wraps(f)
    def decorated_function(*args, **kwargs):

        if "user_id" not in session:
            return redirect(url_for("login"))

        return f(*args, **kwargs)

    return decorated_function


# ==========================================
# TEACHER PROTECTION
# ==========================================

def teacher_required(f):

    @wraps(f)
    @login_required
    def decorated_function(*args, **kwargs):

        if session.get("role", "").lower() != "teacher":

            flash("Only teachers can access this page.")

            return redirect(url_for("dashboard"))

        return f(*args, **kwargs)

    return decorated_function


# ==========================================
# HOME
# ==========================================

@app.route("/")
def home():

    return render_template("index.html")


# ==========================================
# USER REGISTRATION
# ==========================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        role = request.form["role"].strip().lower()

        if not name or not email or not password:

            flash("Please fill all fields.")

            return redirect(url_for("register"))

        if role not in ["student", "teacher"]:

            flash("Please select a valid role.")

            return redirect(url_for("register"))

        if len(password) < 8:

            flash("Password must contain at least 8 characters.")

            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)

        conn = get_db_connection()

        try:

            conn.execute("""
                INSERT INTO users (name, email, password, role)
                VALUES (?, ?, ?, ?)
            """, (
                name,
                email,
                hashed_password,
                role
            ))

            conn.commit()

            flash("Registration successful! Please login.")

            return redirect(url_for("login"))

        except sqlite3.IntegrityError:

            flash("Email already registered.")

        finally:

            conn.close()

    return render_template("register.html")


# ==========================================
# USER LOGIN
# ==========================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form["email"].strip().lower()
        password = request.form["password"]

        conn = get_db_connection()

        user = conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,)
        ).fetchone()

        conn.close()

        if user and check_password_hash(user["password"], password):

            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.")

    return render_template("login.html")


# ==========================================
# DASHBOARD
# ==========================================

@app.route("/dashboard")
@login_required
def dashboard():

    return render_template("dashboard.html")


# ==========================================
# CREATE EXAMINATION
# ==========================================

@app.route("/create_exam", methods=["GET", "POST"])
@teacher_required
def create_exam():

    if request.method == "POST":

        exam_name = request.form["exam_name"].strip()
        subject = request.form["subject"].strip()
        description = request.form.get("description", "").strip()

        try:

            total_marks = int(request.form["total_marks"])

        except (ValueError, TypeError):

            flash("Enter a valid total marks value.")

            return redirect(url_for("create_exam"))

        questions = request.form.getlist("question_text")
        answers = request.form.getlist("correct_answer")
        marks = request.form.getlist("max_marks")

        if not exam_name or not subject or total_marks <= 0:

            flash("Please enter valid examination details.")

            return redirect(url_for("create_exam"))

        if (
            not questions
            or len(questions) != len(answers)
            or len(answers) != len(marks)
        ):

            flash("Please complete all question details.")

            return redirect(url_for("create_exam"))

        try:

            question_data = []

            for question, answer, mark in zip(
                questions,
                answers,
                marks
            ):

                question = question.strip()
                answer = answer.strip()
                mark = int(mark)

                if not question or not answer or mark <= 0:
                    raise ValueError

                question_data.append((question, answer, mark))

            if sum(item[2] for item in question_data) != total_marks:

                flash(
                    "Total marks must equal the sum of question marks."
                )

                return redirect(url_for("create_exam"))

        except (ValueError, TypeError):

            flash("Check your questions, answers and marks.")

            return redirect(url_for("create_exam"))

        conn = get_db_connection()

        try:

            cursor = conn.execute("""
                INSERT INTO exams
                (exam_name, subject, description, total_marks, teacher_id)
                VALUES (?, ?, ?, ?, ?)
            """, (
                exam_name,
                subject,
                description,
                total_marks,
                session["user_id"]
            ))

            exam_id = cursor.lastrowid

            for question, answer, mark in question_data:

                conn.execute("""
                    INSERT INTO questions
                    (exam_id, question_text, correct_answer, max_marks)
                    VALUES (?, ?, ?, ?)
                """, (
                    exam_id,
                    question,
                    answer,
                    mark
                ))

            conn.commit()

            flash("Examination created successfully!")

            return redirect(url_for("view_exams"))

        except sqlite3.Error:

            conn.rollback()

            flash(
                "Unable to create examination. Please try again."
            )

        finally:

            conn.close()

    return render_template("create_exam.html")


# ==========================================
# AI QUESTION GENERATION USING PDF
# ==========================================

@app.route("/generate_questions", methods=["GET", "POST"])
@teacher_required
def generate_questions_page():

    if request.method == "POST":

        file = request.files.get("pdf_file")

        # Check PDF selection
        if not file or file.filename == "":

            flash("Please select a PDF file.")

            return redirect(
                url_for("generate_questions_page")
            )

        # Check PDF extension
        if not file.filename.lower().endswith(".pdf"):

            flash("Only PDF files are allowed.")

            return redirect(
                url_for("generate_questions_page")
            )

        # Validate number of questions
        try:

            num_questions = int(
                request.form.get("num_questions", 10)
            )

            if not 1 <= num_questions <= 30:
                raise ValueError

        except (ValueError, TypeError):

            flash("Choose between 1 and 30 questions.")

            return redirect(
                url_for("generate_questions_page")
            )

        # Get question settings
        question_type = request.form.get(
            "question_type",
            "mixed"
        )

        difficulty = request.form.get(
            "difficulty",
            "medium"
        )

        if question_type not in [
            "MCQ",
            "descriptive",
            "mixed"
        ]:

            flash("Invalid question type.")

            return redirect(
                url_for("generate_questions_page")
            )

        if difficulty not in [
            "easy",
            "medium",
            "hard"
        ]:

            flash("Invalid difficulty.")

            return redirect(
                url_for("generate_questions_page")
            )

        # Create unique PDF filename
        filename = secure_filename(file.filename)

        unique_filename = (
            str(uuid.uuid4()) + "_" + filename
        )

        file_path = os.path.join(
            UPLOAD_FOLDER,
            unique_filename
        )

        # PDF upload and AI generation
        try:

            file.save(file_path)

            print("\nPDF uploaded successfully.")

            # Import existing AI modules
            from ai_engine.ocr import extract_text_from_pdf

            from ai_engine.examiner import generate_questions

            # Extract PDF text
            print("Extracting text from PDF...")

            pdf_text = extract_text_from_pdf(file_path)

            if not pdf_text or not pdf_text.strip():

                flash(
                    "Could not extract text from this PDF."
                )

                return redirect(
                    url_for("generate_questions_page")
                )

            print("PDF text extracted successfully.")

            # Generate questions using Gemini
            print("Generating questions using Gemini AI...")

            questions = generate_questions(
                pdf_text,
                num_questions=num_questions,
                question_type=question_type,
                difficulty=difficulty
            )

            # Check generated questions
            if not questions:

                flash("AI could not generate questions.")

                return redirect(
                    url_for("generate_questions_page")
                )

            # Save AI-generated questions in SQLite
            conn = get_db_connection()

            try:

                for q in questions:

                    conn.execute("""
                        INSERT INTO ai_generated_questions
                        (teacher_id, question, question_type, options,
                         correct_answer, explanation, difficulty)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        session["user_id"],
                        q.get("question", ""),
                        q.get("type", question_type),
                        json.dumps(q.get("options", [])),
                        q.get("answer", ""),
                        q.get("explanation", ""),
                        difficulty
                    ))

                conn.commit()

            finally:

                conn.close()

            print("Questions generated and saved successfully.")

            # Display generated questions
            return render_template(
                "generate_questions.html",
                questions=questions
            )

        except Exception:

            print("\n========== AI GENERATION ERROR ==========")

            traceback.print_exc()

            print("==========================================\n")

            flash(
                "Question generation failed. Check terminal for details."
            )

            return redirect(
                url_for("generate_questions_page")
            )

        finally:

            # Delete temporary uploaded PDF
            if os.path.exists(file_path):

                os.remove(file_path)

    return render_template(
        "generate_questions.html",
        questions=None
    )


# ==========================================
# AI QUESTION BANK
# ==========================================

@app.route("/ai_question_bank")
@teacher_required
def ai_question_bank():

    conn = get_db_connection()

    try:

        questions = conn.execute("""
            SELECT *
            FROM ai_generated_questions
            WHERE teacher_id = ?
            ORDER BY id DESC
        """, (
            session["user_id"],
        )).fetchall()

    finally:

        conn.close()

    return render_template(
        "ai_question_bank.html",
        questions=questions
    )


# ==========================================
# FILE SIZE ERROR HANDLER
# ==========================================

@app.errorhandler(413)
def file_too_large(error):

    flash("PDF file must be smaller than 10 MB.")

    return redirect(
        url_for("generate_questions_page")
    )


# ==========================================
# VIEW TEACHER EXAMINATIONS
# ==========================================

@app.route("/exams")
@teacher_required
def view_exams():

    conn = get_db_connection()

    exams = conn.execute("""
        SELECT * FROM exams
        WHERE teacher_id = ?
        ORDER BY id DESC
    """, (
        session["user_id"],
    )).fetchall()

    conn.close()

    return render_template(
        "exams.html",
        exams=exams
    )


# ==========================================
# VIEW INDIVIDUAL EXAMINATION QUESTIONS
# ==========================================

@app.route("/exam/<int:exam_id>")
@teacher_required
def view_exam(exam_id):

    conn = get_db_connection()

    # Fetch examination details
    exam = conn.execute("""
        SELECT * FROM exams
        WHERE id = ? AND teacher_id = ?
    """, (
        exam_id,
        session["user_id"]
    )).fetchone()

    if exam is None:

        conn.close()

        flash("Examination not found!")

        return redirect(
            url_for("view_exams")
        )

    # Fetch examination questions
    questions = conn.execute("""
        SELECT * FROM questions
        WHERE exam_id = ?
        ORDER BY id ASC
    """, (
        exam_id,
    )).fetchall()

    conn.close()

    return render_template(
        "exam_detail.html",
        exam=exam,
        questions=questions
    )


# ==========================================
# LOGOUT
# ==========================================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(
        url_for("home")
    )


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":

    create_tables()

    app.run(debug=True)
