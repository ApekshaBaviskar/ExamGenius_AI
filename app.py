from ai_engine.student_assistant import generate_student_response
import json
import os
import uuid
import sqlite3
import traceback

from functools import wraps

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    jsonify
)
from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from werkzeug.utils import secure_filename

from database.db import get_db_connection, create_tables
from ai_engine.student_assistant import generate_student_response


# ==========================================
# FLASK CONFIGURATION
# ==========================================

app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY", "change-this-to-a-random-secret-key")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

UPLOAD_FOLDER = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "uploads",
    "questions"
)

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ==========================================
# QUESTION TYPE HELPER
# ==========================================

def is_mcq(question_type):

    question_type = (
        question_type or ""
    ).strip().lower().replace("_", " ")

    return question_type in [
        "mcq",
        "multiple choice"
    ]


# ==========================================
# DATABASE MIGRATION
# ==========================================

def update_database_schema():

    conn = get_db_connection()

    try:

        # Add archive column to exams table if missing

        exam_columns = conn.execute(
            "PRAGMA table_info(exams)"
        ).fetchall()

        existing_exam_columns = [
            column["name"] for column in exam_columns
        ]

        if "is_archived" not in existing_exam_columns:

            conn.execute("""
                ALTER TABLE exams
                ADD COLUMN is_archived INTEGER DEFAULT 0
            """)

            print("Added is_archived column to exams table.")

        # Add evaluation columns to student_answers table

        columns = conn.execute(
            "PRAGMA table_info(student_answers)"
        ).fetchall()

        existing_columns = [
            column["name"] for column in columns
        ]

        if "evaluation_status" not in existing_columns:

            conn.execute("""
                ALTER TABLE student_answers
                ADD COLUMN evaluation_status TEXT DEFAULT 'pending'
            """)

        if "teacher_feedback" not in existing_columns:

            conn.execute("""
                ALTER TABLE student_answers
                ADD COLUMN teacher_feedback TEXT
            """)

        # Mark existing MCQ answers as evaluated

        conn.execute("""
            UPDATE student_answers
            SET evaluation_status = 'evaluated'
            WHERE question_id IN (
                SELECT id
                FROM questions
                WHERE LOWER(
                    REPLACE(
                        COALESCE(question_type, ''),
                        '_',
                        ' '
                    )
                ) IN ('mcq', 'multiple choice')
            )
        """)

        # Mark remaining NULL evaluation statuses as pending

        conn.execute("""
            UPDATE student_answers
            SET evaluation_status = 'pending'
            WHERE evaluation_status IS NULL
        """)

        # Ensure existing exams are active by default

        conn.execute("""
            UPDATE exams
            SET is_archived = 0
            WHERE is_archived IS NULL
        """)

        conn.commit()

        print("Database schema updated successfully.")

    except Exception:

        conn.rollback()
        traceback.print_exc()
        raise

    finally:

        conn.close()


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
# STUDENT PROTECTION
# ==========================================

def student_required(f):

    @wraps(f)
    @login_required
    def decorated_function(*args, **kwargs):

        if session.get("role", "").lower() != "student":

            flash("Only students can access this page.")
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
# REGISTRATION
# ==========================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "").strip().lower()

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
# LOGIN
# ==========================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        selected_role = request.form.get("role", "").strip().lower()

        if selected_role not in ["student", "teacher"]:

            flash("Please select whether you are a Teacher or a Student.")
            return redirect(url_for("login"))

        conn = get_db_connection()

        try:

            user = conn.execute(
                "SELECT * FROM users WHERE email = ?",
                (email,)
            ).fetchone()

        finally:

            conn.close()

        if (
            user
            and check_password_hash(user["password"], password)
            and (user["role"] or "").strip().lower() != selected_role
        ):

            flash(
                f"This account is registered as a "
                f"{(user['role'] or '').strip().lower()}. "
                f"Please select the correct role."
            )
            return redirect(url_for("login"))

        if user and check_password_hash(user["password"], password):

            session.clear()

            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.")

    return render_template("login.html")


# ==========================================
# MAIN DASHBOARD
# ==========================================

@app.route("/dashboard")
@login_required
def dashboard():

    role = session.get("role", "").lower()

    if role == "student":
        return redirect(url_for("student_dashboard"))

    if role == "teacher":

        conn = get_db_connection()

        try:

            stats = conn.execute("""
                SELECT
                    (SELECT COUNT(*) FROM exams
                        WHERE teacher_id = ?
                        AND COALESCE(is_archived, 0) = 0) AS active_exams,
                    (SELECT COUNT(*) FROM exams
                        WHERE teacher_id = ?
                        AND COALESCE(is_archived, 0) = 1) AS archived_exams,
                    (SELECT COUNT(*) FROM questions q
                        JOIN exams e ON e.id = q.exam_id
                        WHERE e.teacher_id = ?) AS total_questions,
                    (SELECT COUNT(*) FROM exam_attempts a
                        JOIN exams e ON e.id = a.exam_id
                        WHERE e.teacher_id = ?
                        AND a.status = 'submitted') AS submissions
            """, (session["user_id"],) * 4).fetchone()

            recent_exams = conn.execute("""
                SELECT e.*, COUNT(q.id) AS question_count
                FROM exams e
                LEFT JOIN questions q ON q.exam_id = e.id
                WHERE e.teacher_id = ?
                AND COALESCE(e.is_archived, 0) = 0
                GROUP BY e.id
                ORDER BY e.id DESC
                LIMIT 4
            """, (session["user_id"],)).fetchall()

        finally:

            conn.close()

        return render_template(
            "dashboard.html",
            stats=stats,
            recent_exams=recent_exams,
            teacher_name=session.get("name")
        )

    session.clear()

    flash("Invalid user role. Please login again.")
    return redirect(url_for("login"))


# ==========================================
# STUDENT DASHBOARD
# ==========================================

@app.route("/student_dashboard")
@student_required
def student_dashboard():

    conn = get_db_connection()

    try:

        exams = conn.execute("""
            SELECT
                e.id,
                e.exam_name,
                e.subject,
                e.description,
                e.total_marks,
                e.created_at,
                u.name AS teacher_name,
                COUNT(q.id) AS question_count

            FROM exams e

            JOIN users u
                ON e.teacher_id = u.id

            LEFT JOIN questions q
                ON e.id = q.exam_id

            WHERE COALESCE(e.is_archived, 0) = 0

            GROUP BY e.id

            ORDER BY e.id DESC
        """).fetchall()

        return render_template(
            "student_dashboard.html",
            exams=exams,
            total_exams=len(exams),
            student_name=session.get("name")
        )

    finally:

        conn.close()


# ==========================================
# CREATE EXAMINATION
# ==========================================

@app.route("/create_exam", methods=["GET", "POST"])
@teacher_required
def create_exam():

    conn = get_db_connection()

    try:

        if request.method == "POST":

            exam_name = request.form.get("exam_name", "").strip()
            subject = request.form.get("subject", "").strip()

            description = request.form.get(
                "description", ""
            ).strip()

            try:

                total_marks = int(
                    request.form.get("total_marks", 0)
                )

                if total_marks <= 0:
                    raise ValueError

            except (ValueError, TypeError):

                flash("Enter a valid total marks value.")
                return redirect(url_for("create_exam"))

            questions = request.form.getlist("question_text")
            answers = request.form.getlist("correct_answer")
            marks = request.form.getlist("max_marks")

            selected_ids = request.form.getlist(
                "selected_ai_questions"
            )

            question_data = []

            if len(questions) != len(answers) or len(answers) != len(marks):

                flash("Please complete all manual question details.")
                return redirect(url_for("create_exam"))

            try:

                # MANUAL QUESTIONS

                for question, answer, mark in zip(
                    questions,
                    answers,
                    marks
                ):

                    question = question.strip()
                    answer = answer.strip()
                    mark = mark.strip()

                    if not question and not answer and not mark:
                        continue

                    if not question or not answer or not mark:
                        raise ValueError

                    mark = int(mark)

                    if mark <= 0:
                        raise ValueError

                    question_data.append({
                        "question": question,
                        "answer": answer,
                        "marks": mark,
                        "type": "descriptive",
                        "options": None,
                        "explanation": None
                    })

                # SELECTED AI QUESTIONS

                valid_ids = [int(i) for i in selected_ids]

                if len(valid_ids) != len(set(valid_ids)):
                    raise ValueError

                if valid_ids:

                    placeholders = ",".join(
                        "?" for _ in valid_ids
                    )

                    selected_questions = conn.execute(
                        f"""
                        SELECT *
                        FROM ai_generated_questions
                        WHERE teacher_id = ?
                        AND id IN ({placeholders})
                        """,
                        [session["user_id"]] + valid_ids
                    ).fetchall()

                    if len(selected_questions) != len(valid_ids):
                        raise ValueError

                    for q in selected_questions:

                        question_data.append({
                            "question": q["question"],
                            "answer": q["correct_answer"],
                            "marks": 1,
                            "type": q["question_type"] or "descriptive",
                            "options": q["options"],
                            "explanation": q["explanation"]
                        })

                if not exam_name or not subject:
                    raise ValueError

                if not question_data:

                    flash("Please add or select at least one question.")
                    return redirect(url_for("create_exam"))

                calculated_marks = sum(
                    q["marks"] for q in question_data
                )

                if calculated_marks != total_marks:

                    flash(
                        "Total marks must equal the sum of question marks. "
                        f"Current question marks: {calculated_marks}"
                    )

                    return redirect(url_for("create_exam"))

            except (ValueError, TypeError):

                flash(
                    "Check your questions, answers, marks and AI selections."
                )

                return redirect(url_for("create_exam"))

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

            for q in question_data:

                conn.execute("""
                    INSERT INTO questions
                    (
                        exam_id,
                        question_text,
                        correct_answer,
                        max_marks,
                        question_type,
                        options,
                        explanation
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    exam_id,
                    q["question"],
                    q["answer"],
                    q["marks"],
                    q["type"],
                    q["options"],
                    q["explanation"]
                ))

            conn.commit()

            flash("Examination created successfully!")
            return redirect(url_for("view_exams"))

        ai_questions = conn.execute("""
            SELECT *
            FROM ai_generated_questions
            WHERE teacher_id = ?
            ORDER BY id DESC
        """, (session["user_id"],)).fetchall()

        return render_template(
            "create_exam.html",
            ai_questions=ai_questions
        )

    except sqlite3.Error:

        conn.rollback()
        traceback.print_exc()

        flash("Database error while creating examination.")
        return redirect(url_for("create_exam"))

    finally:

        conn.close()


# ==========================================
# AI QUESTION GENERATION
# ==========================================

@app.route("/generate_questions", methods=["GET", "POST"])
@teacher_required
def generate_questions_page():

    if request.method == "POST":

        file = request.files.get("pdf_file")

        if not file or file.filename == "":

            flash("Please select a PDF file.")
            return redirect(url_for("generate_questions_page"))

        if not file.filename.lower().endswith(".pdf"):

            flash("Only PDF files are allowed.")
            return redirect(url_for("generate_questions_page"))

        try:

            num_questions = int(
                request.form.get("num_questions", 10)
            )

            if not 1 <= num_questions <= 30:
                raise ValueError

        except (ValueError, TypeError):

            flash("Choose between 1 and 30 questions.")
            return redirect(url_for("generate_questions_page"))

        question_type = request.form.get("question_type", "mixed")
        difficulty = request.form.get("difficulty", "medium")

        if question_type not in ["MCQ", "descriptive", "mixed"]:

            flash("Invalid question type.")
            return redirect(url_for("generate_questions_page"))

        if difficulty not in ["easy", "medium", "hard"]:

            flash("Invalid difficulty.")
            return redirect(url_for("generate_questions_page"))

        filename = secure_filename(file.filename)

        unique_filename = str(uuid.uuid4()) + "_" + filename

        file_path = os.path.join(
            UPLOAD_FOLDER,
            unique_filename
        )

        try:

            file.save(file_path)

            print("\nPDF uploaded successfully.")

            from ai_engine.ocr import extract_text_from_pdf
            from ai_engine.examiner import generate_questions

            print("Extracting text from PDF...")

            pdf_text = extract_text_from_pdf(file_path)

            if not pdf_text or not pdf_text.strip():

                flash("Could not extract text from this PDF.")
                return redirect(url_for("generate_questions_page"))

            print("PDF text extracted successfully.")
            print("Generating questions using Gemini AI...")

            questions = generate_questions(
                pdf_text,
                num_questions=num_questions,
                question_type=question_type,
                difficulty=difficulty
            )

            if not questions:

                flash("AI could not generate questions.")
                return redirect(url_for("generate_questions_page"))

            conn = get_db_connection()

            try:

                for q in questions:

                    conn.execute("""
                        INSERT INTO ai_generated_questions
                        (
                            teacher_id,
                            question,
                            question_type,
                            options,
                            correct_answer,
                            explanation,
                            difficulty
                        )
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

            return redirect(url_for("generate_questions_page"))

        finally:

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
        """, (session["user_id"],)).fetchall()

    finally:

        conn.close()

    return render_template(
        "ai_question_bank.html",
        questions=questions
    )


# ==========================================
# FILE SIZE ERROR
# ==========================================

@app.errorhandler(413)
def file_too_large(error):

    flash("PDF file must be smaller than 10 MB.")

    return redirect(url_for("generate_questions_page"))


# ==========================================
# TEACHER ACTIVE EXAMINATIONS
# ==========================================

@app.route("/exams")
@teacher_required
def view_exams():

    conn = get_db_connection()

    try:

        exams = conn.execute("""
            SELECT *
            FROM exams
            WHERE teacher_id = ?
            AND COALESCE(is_archived, 0) = 0
            ORDER BY id DESC
        """, (session["user_id"],)).fetchall()

    finally:

        conn.close()

    return render_template(
        "exams.html",
        exams=exams
    )


# ==========================================
# ARCHIVE EXAMINATION
# ==========================================

@app.route("/archive_exam/<int:exam_id>", methods=["POST"])
@teacher_required
def archive_exam(exam_id):

    conn = get_db_connection()

    try:

        result = conn.execute("""
            UPDATE exams
            SET is_archived = 1
            WHERE id = ?
            AND teacher_id = ?
            AND COALESCE(is_archived, 0) = 0
        """, (
            exam_id,
            session["user_id"]
        ))

        conn.commit()

        if result.rowcount > 0:

            flash("Examination archived successfully!")

        else:

            flash("Examination not found or already archived.")

    except sqlite3.Error:

        conn.rollback()
        traceback.print_exc()

        flash("Unable to archive examination.")

    finally:

        conn.close()

    return redirect(url_for("view_exams"))


# ==========================================
# VIEW ARCHIVED EXAMINATIONS
# ==========================================

@app.route("/archived_exams")
@teacher_required
def archived_exams():

    conn = get_db_connection()

    try:

        exams = conn.execute("""
            SELECT *
            FROM exams
            WHERE teacher_id = ?
            AND is_archived = 1
            ORDER BY id DESC
        """, (session["user_id"],)).fetchall()

    finally:

        conn.close()

    return render_template(
        "archived_exams.html",
        exams=exams
    )


# ==========================================
# RESTORE ARCHIVED EXAMINATION
# ==========================================

@app.route("/restore_exam/<int:exam_id>", methods=["POST"])
@teacher_required
def restore_exam(exam_id):

    conn = get_db_connection()

    try:

        result = conn.execute("""
            UPDATE exams
            SET is_archived = 0
            WHERE id = ?
            AND teacher_id = ?
            AND is_archived = 1
        """, (
            exam_id,
            session["user_id"]
        ))

        conn.commit()

        if result.rowcount > 0:

            flash("Examination restored successfully!")

        else:

            flash("Archived examination not found.")

    except sqlite3.Error:

        conn.rollback()
        traceback.print_exc()

        flash("Unable to restore examination.")

    finally:

        conn.close()

    return redirect(url_for("archived_exams"))


# ==========================================
# VIEW INDIVIDUAL EXAM
# ==========================================

@app.route("/exam/<int:exam_id>")
@teacher_required
def view_exam(exam_id):

    conn = get_db_connection()

    try:

        exam = conn.execute("""
            SELECT *
            FROM exams
            WHERE id = ?
            AND teacher_id = ?
        """, (
            exam_id,
            session["user_id"]
        )).fetchone()

        if not exam:

            flash("Examination not found!")
            return redirect(url_for("view_exams"))

        questions = conn.execute("""
            SELECT *
            FROM questions
            WHERE exam_id = ?
            ORDER BY id ASC
        """, (exam_id,)).fetchall()

        return render_template(
            "exam_detail.html",
            exam=exam,
            questions=questions
        )

    finally:

        conn.close()


# ==========================================
# STUDENT AVAILABLE EXAMINATIONS
# ==========================================

@app.route("/student/exams")
@student_required
def student_exams():

    return redirect(url_for("student_dashboard"))


# ==========================================
# START / RESUME EXAMINATION
# ==========================================

@app.route("/attempt_exam/<int:exam_id>")
@student_required
def attempt_exam(exam_id):

    conn = get_db_connection()

    try:

        # Archived examinations cannot be started or resumed

        exam = conn.execute("""
            SELECT *
            FROM exams
            WHERE id = ?
            AND COALESCE(is_archived, 0) = 0
        """, (exam_id,)).fetchone()

        if not exam:

            flash("This examination is unavailable or has been archived.")
            return redirect(url_for("student_exams"))

        questions = conn.execute("""
            SELECT *
            FROM questions
            WHERE exam_id = ?
            ORDER BY id ASC
        """, (exam_id,)).fetchall()

        if not questions:

            flash("This examination has no questions.")
            return redirect(url_for("student_exams"))

        student_id = session["user_id"]

        attempt = conn.execute("""
            SELECT *
            FROM exam_attempts
            WHERE exam_id = ?
            AND student_id = ?
            ORDER BY id DESC
            LIMIT 1
        """, (
            exam_id,
            student_id
        )).fetchone()

        if attempt:

            if attempt["status"] == "submitted":

                return redirect(
                    url_for("result", attempt_id=attempt["id"])
                )

            attempt_id = attempt["id"]

        else:

            cursor = conn.execute("""
                INSERT INTO exam_attempts
                (exam_id, student_id, score, status)
                VALUES (?, ?, 0, 'in_progress')
            """, (
                exam_id,
                student_id
            ))

            attempt_id = cursor.lastrowid
            conn.commit()

        saved_answers = conn.execute("""
            SELECT question_id, answer_text
            FROM student_answers
            WHERE attempt_id = ?
        """, (attempt_id,)).fetchall()

        answer_map = {
            row["question_id"]: row["answer_text"]
            for row in saved_answers
        }

        return render_template(
            "attempt_exam.html",
            exam=exam,
            questions=questions,
            attempt={"id": attempt_id},
            attempt_id=attempt_id,
            saved_answers=answer_map
        )

    finally:

        conn.close()


# ==========================================
# SUBMIT EXAMINATION
# ==========================================

@app.route("/submit_exam/<int:attempt_id>", methods=["POST"])
@student_required
def submit_exam(attempt_id):

    conn = get_db_connection()

    try:

        attempt = conn.execute("""
            SELECT *
            FROM exam_attempts
            WHERE id = ?
            AND student_id = ?
        """, (
            attempt_id,
            session["user_id"]
        )).fetchone()

        if not attempt:

            flash("Examination attempt not found.")
            return redirect(url_for("student_exams"))

        if attempt["status"] == "submitted":

            return redirect(
                url_for("result", attempt_id=attempt_id)
            )

        questions = conn.execute("""
            SELECT *
            FROM questions
            WHERE exam_id = ?
            ORDER BY id ASC
        """, (attempt["exam_id"],)).fetchall()

        total_score = 0

        for q in questions:

            question_id = q["id"]

            answer = request.form.get(
                f"answer_{question_id}", ""
            ).strip()

            correct_answer = (
                q["correct_answer"] or ""
            ).strip()

            awarded_marks = 0

            if is_mcq(q["question_type"]):

                if (
                    answer
                    and answer.casefold() == correct_answer.casefold()
                ):
                    awarded_marks = q["max_marks"]

                evaluation_status = "evaluated"

            else:

                evaluation_status = "pending"

            total_score += awarded_marks

            conn.execute("""
                INSERT INTO student_answers
                (
                    attempt_id,
                    question_id,
                    answer_text,
                    awarded_marks,
                    evaluation_status
                )
                VALUES (?, ?, ?, ?, ?)

                ON CONFLICT(attempt_id, question_id)
                DO UPDATE SET
                    answer_text = excluded.answer_text,
                    awarded_marks = excluded.awarded_marks,
                    evaluation_status = excluded.evaluation_status
            """, (
                attempt_id,
                question_id,
                answer,
                awarded_marks,
                evaluation_status
            ))

        conn.execute("""
            UPDATE exam_attempts
            SET score = ?,
                status = 'submitted',
                submitted_at = CURRENT_TIMESTAMP
            WHERE id = ?
            AND student_id = ?
        """, (
            total_score,
            attempt_id,
            session["user_id"]
        ))

        conn.commit()

        flash("Examination submitted successfully!")

        return redirect(
            url_for("result", attempt_id=attempt_id)
        )

    except Exception:

        conn.rollback()
        traceback.print_exc()

        flash("Something went wrong while submitting your examination.")

        return redirect(url_for("student_exams"))

    finally:

        conn.close()


# ==========================================
# TEACHER EVALUATION DASHBOARD
# ==========================================

@app.route("/teacher/evaluations")
@teacher_required
def teacher_evaluations():

    conn = get_db_connection()

    try:

        attempts = conn.execute("""
            SELECT
                a.id AS attempt_id,
                a.status,
                a.submitted_at,
                a.score,
                e.exam_name,
                e.subject,
                e.total_marks,
                u.name AS student_name,

                COUNT(
                    CASE
                        WHEN LOWER(
                            REPLACE(
                                TRIM(COALESCE(q.question_type, '')),
                                '_',
                                ' '
                            )
                        ) NOT IN ('mcq', 'multiple choice')
                        AND sa.evaluation_status = 'pending'
                        THEN 1
                    END
                ) AS pending_questions,

                COUNT(
                    CASE
                        WHEN LOWER(
                            REPLACE(
                                TRIM(COALESCE(q.question_type, '')),
                                '_',
                                ' '
                            )
                        ) NOT IN ('mcq', 'multiple choice')
                        AND sa.evaluation_status = 'evaluated'
                        THEN 1
                    END
                ) AS evaluated_questions,

                COUNT(
                    CASE
                        WHEN LOWER(
                            REPLACE(
                                TRIM(COALESCE(q.question_type, '')),
                                '_',
                                ' '
                            )
                        ) NOT IN ('mcq', 'multiple choice')
                        THEN 1
                    END
                ) AS descriptive_questions

            FROM exam_attempts a

            JOIN exams e
                ON a.exam_id = e.id

            JOIN users u
                ON a.student_id = u.id

            LEFT JOIN student_answers sa
                ON a.id = sa.attempt_id

            LEFT JOIN questions q
                ON sa.question_id = q.id
                AND q.exam_id = a.exam_id

            WHERE e.teacher_id = ?
            AND a.status = 'submitted'

            GROUP BY a.id

            ORDER BY a.submitted_at DESC

        """, (session["user_id"],)).fetchall()

        updated_attempts = []

        for row in attempts:

            attempt = dict(row)

            total = attempt["descriptive_questions"] or 0
            pending = attempt["pending_questions"] or 0
            evaluated = attempt["evaluated_questions"] or 0

            if total == 0 or pending == 0:
                attempt["evaluation_status"] = "completed"

            elif evaluated == 0:
                attempt["evaluation_status"] = "pending"

            else:
                attempt["evaluation_status"] = "in_progress"

            updated_attempts.append(attempt)

        return render_template(
            "teacher_evaluations.html",
            attempts=updated_attempts
        )

    finally:

        conn.close()


# ==========================================
# TEACHER EVALUATE DESCRIPTIVE ANSWERS
# ==========================================

@app.route(
    "/teacher/evaluate/<int:attempt_id>",
    methods=["GET", "POST"]
)
@teacher_required
def evaluate_attempt(attempt_id):

    conn = get_db_connection()

    try:

        attempt = conn.execute("""
            SELECT
                a.*,
                e.exam_name,
                e.subject,
                e.total_marks,
                u.name AS student_name

            FROM exam_attempts a

            JOIN exams e
                ON a.exam_id = e.id

            JOIN users u
                ON a.student_id = u.id

            WHERE a.id = ?
            AND e.teacher_id = ?
            AND a.status = 'submitted'
        """, (
            attempt_id,
            session["user_id"]
        )).fetchone()

        if not attempt:

            flash("Submitted examination not found.")
            return redirect(url_for("teacher_evaluations"))

        if request.method == "POST":

            questions = conn.execute("""
                SELECT
                    q.id,
                    q.max_marks,
                    q.question_type,
                    sa.answer_text,
                    sa.evaluation_status

                FROM questions q

                JOIN student_answers sa
                    ON q.id = sa.question_id

                WHERE q.exam_id = ?
                AND sa.attempt_id = ?
            """, (
                attempt["exam_id"],
                attempt_id
            )).fetchall()

            try:

                for q in questions:

                    if is_mcq(q["question_type"]):
                        continue

                    question_id = q["id"]

                    marks_value = request.form.get(
                        f"marks_{question_id}", ""
                    ).strip()

                    feedback = request.form.get(
                        f"feedback_{question_id}", ""
                    ).strip()

                    if marks_value == "":
                        continue

                    awarded_marks = float(marks_value)
                    maximum_marks = float(q["max_marks"])

                    if awarded_marks < 0 or awarded_marks > maximum_marks:

                        raise ValueError(
                            f"Marks for question {question_id} "
                            f"must be between 0 and {maximum_marks}."
                        )

                    conn.execute("""
                        UPDATE student_answers

                        SET awarded_marks = ?,
                            evaluation_status = 'evaluated',
                            teacher_feedback = ?

                        WHERE attempt_id = ?
                        AND question_id = ?
                    """, (
                        awarded_marks,
                        feedback,
                        attempt_id,
                        question_id
                    ))

                # Recalculate total score after grading

                new_score = conn.execute("""
                    SELECT COALESCE(SUM(awarded_marks), 0)
                    FROM student_answers
                    WHERE attempt_id = ?
                """, (attempt_id,)).fetchone()[0]

                conn.execute("""
                    UPDATE exam_attempts
                    SET score = ?
                    WHERE id = ?
                """, (
                    new_score,
                    attempt_id
                ))

                conn.commit()

                flash("Marks saved successfully!")

                return redirect(
                    url_for(
                        "evaluate_attempt",
                        attempt_id=attempt_id
                    )
                )

            except (ValueError, TypeError) as error:

                conn.rollback()

                flash(str(error))

                return redirect(
                    url_for(
                        "evaluate_attempt",
                        attempt_id=attempt_id
                    )
                )

        questions = conn.execute("""
            SELECT
                q.id,
                q.question_text,
                q.correct_answer,
                q.max_marks,
                q.question_type,
                q.explanation,

                sa.answer_text,
                sa.awarded_marks,
                sa.evaluation_status,
                sa.teacher_feedback

            FROM questions q

            JOIN student_answers sa
                ON q.id = sa.question_id

            WHERE q.exam_id = ?
            AND sa.attempt_id = ?

            ORDER BY q.id ASC
        """, (
            attempt["exam_id"],
            attempt_id
        )).fetchall()

        pending_marks = sum(
            q["max_marks"]
            for q in questions
            if not is_mcq(q["question_type"])
            and q["evaluation_status"] != "evaluated"
        )

        return render_template(
            "teacher_evaluate.html",
            attempt=attempt,
            questions=questions,
            pending_marks=pending_marks
        )

    finally:

        conn.close()


# ==========================================
# STUDENT RESULT
# ==========================================

@app.route("/result/<int:attempt_id>")
@student_required
def result(attempt_id):

    conn = get_db_connection()

    try:

        result_data = conn.execute("""
            SELECT
                a.*,
                e.exam_name,
                e.subject,
                e.total_marks,
                u.name AS student_name

            FROM exam_attempts a

            JOIN exams e
                ON a.exam_id = e.id

            JOIN users u
                ON a.student_id = u.id

            WHERE a.id = ?
            AND a.student_id = ?
        """, (
            attempt_id,
            session["user_id"]
        )).fetchone()

        if not result_data:

            flash("Result not found.")
            return redirect(url_for("student_dashboard"))

        if result_data["status"] != "submitted":

            flash("Please submit your examination first.")

            return redirect(
                url_for(
                    "attempt_exam",
                    exam_id=result_data["exam_id"]
                )
            )

        questions = conn.execute("""
            SELECT
                q.id,
                q.max_marks,
                q.question_type,
                sa.evaluation_status

            FROM questions q

            LEFT JOIN student_answers sa
                ON q.id = sa.question_id
                AND sa.attempt_id = ?

            WHERE q.exam_id = ?
        """, (
            attempt_id,
            result_data["exam_id"]
        )).fetchall()

        total_questions = len(questions)

        pending_questions = [
            q for q in questions
            if not is_mcq(q["question_type"])
            and q["evaluation_status"] != "evaluated"
        ]

        pending = len(pending_questions)

        pending_marks = sum(
            q["max_marks"] for q in pending_questions
        )

        total_marks = result_data["total_marks"] or 0
        obtained_marks = result_data["score"] or 0

        percentage = (
            (obtained_marks / total_marks) * 100
            if total_marks > 0 else 0
        )

        return render_template(
            "result.html",
            result=result_data,
            exam=result_data,
            total_questions=total_questions,
            total_marks=total_marks,
            obtained_marks=obtained_marks,
            pending=pending,
            pending_marks=pending_marks,
            percentage=round(percentage, 2)
        )

    finally:

        conn.close()


# ==========================================
# DETAILED STUDENT MARKSHEET
# ==========================================

@app.route("/marksheet/<int:attempt_id>")
@student_required
def marksheet(attempt_id):

    conn = get_db_connection()

    try:

        attempt = conn.execute("""
            SELECT
                a.*,
                e.exam_name,
                e.subject,
                e.total_marks,
                u.name AS student_name,
                u.email AS student_email

            FROM exam_attempts a

            JOIN exams e
                ON a.exam_id = e.id

            JOIN users u
                ON a.student_id = u.id

            WHERE a.id = ?
            AND a.student_id = ?
        """, (
            attempt_id,
            session["user_id"]
        )).fetchone()

        if not attempt:

            flash("Marksheet not found.")
            return redirect(url_for("student_dashboard"))

        if attempt["status"] != "submitted":

            flash("Submit your examination to view the marksheet.")

            return redirect(
                url_for(
                    "attempt_exam",
                    exam_id=attempt["exam_id"]
                )
            )

        questions = conn.execute("""
            SELECT
                q.id,
                q.question_text,
                q.correct_answer,
                q.max_marks,
                q.question_type,
                q.explanation,

                sa.answer_text,
                sa.awarded_marks,
                sa.evaluation_status,
                sa.teacher_feedback

            FROM questions q

            LEFT JOIN student_answers sa
                ON q.id = sa.question_id
                AND sa.attempt_id = ?

            WHERE q.exam_id = ?

            ORDER BY q.id ASC
        """, (
            attempt_id,
            attempt["exam_id"]
        )).fetchall()

        total_marks = attempt["total_marks"] or 0
        obtained_marks = attempt["score"] or 0

        percentage = (
            (obtained_marks / total_marks) * 100
            if total_marks > 0 else 0
        )

        pending_questions = [
            q for q in questions
            if not is_mcq(q["question_type"])
            and q["evaluation_status"] != "evaluated"
        ]

        pending = len(pending_questions)

        pending_marks = sum(
            q["max_marks"] for q in pending_questions
        )

        return render_template(
            "marksheet.html",
            attempt=attempt,
            questions=questions,
            percentage=round(percentage, 2),
            pending=pending,
            pending_marks=pending_marks
        )

    finally:

        conn.close()

        # ==========================================
# STUDENT AI ASSISTANT
# ==========================================

@app.route("/student/ask_ai", methods=["POST"])
@student_required
def student_ask_ai():

    try:

        data = request.get_json(silent=True) or {}

        # The dashboard sends "message" / "chat_history".
        # "question" / "history" are also accepted.
        question = (
            data.get("message")
            or data.get("question")
            or ""
        ).strip()

        chat_history = (
            data.get("chat_history")
            or data.get("history")
            or []
        )

        if not question:
            return jsonify({
                "success": False,
                "error": "Please enter your question."
            }), 400

        if len(question) > 2000:
            return jsonify({
                "success": False,
                "error": "Question is too long. Maximum 2000 characters."
            }), 400

        answer = generate_student_response(
            question,
            chat_history,
            {"Student name": session.get("name", "Student")}
        )

        return jsonify({
            "success": True,
            "answer": answer
        })

    except ValueError as error:

        return jsonify({
            "success": False,
            "error": str(error)
        }), 400

    except Exception as error:

        print("Student AI Assistant Error:", repr(error))

        return jsonify({
            "success": False,
            "error": (
                "Sorry, the AI assistant is temporarily "
                "unavailable. Please try again."
            )
        }), 500


# ==========================================
# DELETE EXAMINATION (TEACHER)
# ==========================================

@app.route("/delete_exam/<int:exam_id>", methods=["POST"])
@teacher_required
def delete_exam(exam_id):

    came_from_archive = request.form.get("from") == "archive"

    conn = get_db_connection()

    try:

        exam = conn.execute("""
            SELECT exam_name FROM exams
            WHERE id = ? AND teacher_id = ?
        """, (exam_id, session["user_id"])).fetchone()

        if not exam:

            flash("Examination not found.")

        else:

            # Questions, attempts and answers are removed
            # automatically (ON DELETE CASCADE).
            conn.execute(
                "DELETE FROM exams WHERE id = ? AND teacher_id = ?",
                (exam_id, session["user_id"])
            )

            conn.commit()

            flash(
                f"Examination \"{exam['exam_name']}\" "
                f"deleted permanently."
            )

    except sqlite3.Error:

        conn.rollback()
        traceback.print_exc()
        flash("Unable to delete examination.")

    finally:

        conn.close()

    return redirect(
        url_for("archived_exams" if came_from_archive else "view_exams")
    )


# ==========================================
# DELETE A QUESTION FROM AN EXAM (TEACHER)
# ==========================================

@app.route(
    "/exam/<int:exam_id>/delete_question/<int:question_id>",
    methods=["POST"]
)
@teacher_required
def delete_question(exam_id, question_id):

    conn = get_db_connection()

    try:

        exam = conn.execute("""
            SELECT id FROM exams
            WHERE id = ? AND teacher_id = ?
        """, (exam_id, session["user_id"])).fetchone()

        if not exam:

            flash("Examination not found.")
            return redirect(url_for("view_exams"))

        deleted = conn.execute("""
            DELETE FROM questions
            WHERE id = ? AND exam_id = ?
        """, (question_id, exam_id)).rowcount

        if deleted:

            # Keep exam total and student scores consistent.
            conn.execute("""
                UPDATE exams
                SET total_marks = COALESCE((
                    SELECT SUM(max_marks) FROM questions
                    WHERE exam_id = ?
                ), 0)
                WHERE id = ?
            """, (exam_id, exam_id))

            conn.execute("""
                UPDATE exam_attempts
                SET score = COALESCE((
                    SELECT SUM(awarded_marks)
                    FROM student_answers
                    WHERE attempt_id = exam_attempts.id
                ), 0)
                WHERE exam_id = ?
            """, (exam_id,))

            conn.commit()

            flash("Question deleted. Exam total marks were updated.")

        else:

            flash("Question not found.")

    except sqlite3.Error:

        conn.rollback()
        traceback.print_exc()
        flash("Unable to delete question.")

    finally:

        conn.close()

    return redirect(url_for("view_exam", exam_id=exam_id))


# ==========================================
# TEACHER <-> STUDENT MESSAGING
# ==========================================

def unread_message_count(user_id):

    conn = get_db_connection()

    try:

        return conn.execute("""
            SELECT COUNT(*) FROM messages
            WHERE receiver_id = ? AND is_read = 0
        """, (user_id,)).fetchone()[0]

    finally:

        conn.close()


@app.context_processor
def inject_unread_messages():

    if "user_id" in session:

        try:
            return {"unread_messages": unread_message_count(session["user_id"])}
        except sqlite3.Error:
            pass

    return {"unread_messages": 0}


def opposite_role():

    return (
        "student"
        if session.get("role", "").lower() == "teacher"
        else "teacher"
    )


@app.route("/messages")
@login_required
def messages_page():

    return render_template(
        "messages.html",
        my_role=session.get("role", "").lower(),
        other_role=opposite_role(),
        back_url=url_for("dashboard")
    )


@app.route("/messages/contacts")
@login_required
def messages_contacts():

    me = session["user_id"]

    conn = get_db_connection()

    try:

        rows = conn.execute("""
            SELECT
                u.id,
                u.name,
                (SELECT body FROM messages m
                    WHERE (m.sender_id = u.id AND m.receiver_id = ?)
                       OR (m.sender_id = ? AND m.receiver_id = u.id)
                    ORDER BY m.id DESC LIMIT 1) AS last_message,
                (SELECT created_at FROM messages m
                    WHERE (m.sender_id = u.id AND m.receiver_id = ?)
                       OR (m.sender_id = ? AND m.receiver_id = u.id)
                    ORDER BY m.id DESC LIMIT 1) AS last_time,
                (SELECT COUNT(*) FROM messages m
                    WHERE m.sender_id = u.id
                      AND m.receiver_id = ?
                      AND m.is_read = 0) AS unread
            FROM users u
            WHERE LOWER(TRIM(u.role)) = ?
            ORDER BY (last_time IS NULL), last_time DESC, u.name ASC
        """, (me, me, me, me, me, opposite_role())).fetchall()

        return jsonify([dict(r) for r in rows])

    finally:

        conn.close()


@app.route("/messages/thread/<int:other_id>")
@login_required
def messages_thread(other_id):

    me = session["user_id"]
    after_id = request.args.get("after", 0, type=int)

    conn = get_db_connection()

    try:

        other = conn.execute("""
            SELECT id, name FROM users
            WHERE id = ? AND LOWER(TRIM(role)) = ?
        """, (other_id, opposite_role())).fetchone()

        if not other:
            return jsonify({"error": "User not found."}), 404

        conn.execute("""
            UPDATE messages SET is_read = 1
            WHERE sender_id = ? AND receiver_id = ? AND is_read = 0
        """, (other_id, me))

        conn.commit()

        rows = conn.execute("""
            SELECT id, sender_id, body, created_at
            FROM messages
            WHERE id > ?
              AND ((sender_id = ? AND receiver_id = ?)
                OR (sender_id = ? AND receiver_id = ?))
            ORDER BY id ASC
        """, (after_id, me, other_id, other_id, me)).fetchall()

        return jsonify({
            "name": other["name"],
            "messages": [
                {
                    "id": r["id"],
                    "mine": r["sender_id"] == me,
                    "body": r["body"],
                    "time": r["created_at"]
                }
                for r in rows
            ]
        })

    finally:

        conn.close()


@app.route("/messages/send/<int:other_id>", methods=["POST"])
@login_required
def messages_send(other_id):

    data = request.get_json(silent=True) or {}
    body = (data.get("body") or "").strip()

    if not body:
        return jsonify({"error": "Message cannot be empty."}), 400

    if len(body) > 2000:
        return jsonify({"error": "Message is too long (max 2000)."}), 400

    conn = get_db_connection()

    try:

        other = conn.execute("""
            SELECT id FROM users
            WHERE id = ? AND LOWER(TRIM(role)) = ?
        """, (other_id, opposite_role())).fetchone()

        if not other:
            return jsonify({"error": "User not found."}), 404

        conn.execute("""
            INSERT INTO messages (sender_id, receiver_id, body)
            VALUES (?, ?, ?)
        """, (session["user_id"], other_id, body))

        conn.commit()

        return jsonify({"success": True})

    finally:

        conn.close()


@app.route("/messages/unread")
@login_required
def messages_unread():

    return jsonify({"count": unread_message_count(session["user_id"])})


# ==========================================
# LOGOUT
# ==========================================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("home"))


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":

    create_tables()

    update_database_schema()

    app.run(debug=True)
