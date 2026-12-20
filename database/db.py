import sqlite3
import os

# ==========================================
# DATABASE CONFIGURATION
# ==========================================

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "examgenius.db")


# ==========================================
# DATABASE CONNECTION
# ==========================================

def get_db_connection():

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


# ==========================================
# CREATE DATABASE TABLES
# ==========================================

def create_tables():

    conn = get_db_connection()

    try:

        # =====================================
        # USERS TABLE
        # =====================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL
            )
        """)

        # =====================================
        # EXAMS TABLE
        # =====================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS exams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_name TEXT NOT NULL,
                subject TEXT NOT NULL,
                description TEXT,
                total_marks INTEGER NOT NULL,
                teacher_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_archived INTEGER NOT NULL DEFAULT 0,

                FOREIGN KEY (teacher_id)
                    REFERENCES users(id)
            )
        """)

        # =====================================
        # QUESTIONS TABLE
        # =====================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_id INTEGER NOT NULL,
                question_text TEXT NOT NULL,
                correct_answer TEXT NOT NULL,
                max_marks INTEGER NOT NULL,
                question_type TEXT,
                options TEXT,
                explanation TEXT,

                FOREIGN KEY (exam_id)
                    REFERENCES exams(id) ON DELETE CASCADE
            )
        """)

        # =====================================
        # AI GENERATED QUESTIONS TABLE
        # =====================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS ai_generated_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                teacher_id INTEGER NOT NULL,
                question TEXT NOT NULL,
                question_type TEXT,
                options TEXT,
                correct_answer TEXT NOT NULL,
                explanation TEXT,
                difficulty TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (teacher_id)
                    REFERENCES users(id)
            )
        """)

        # =====================================
        # EXAM ATTEMPTS TABLE
        # =====================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS exam_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                score REAL DEFAULT 0,
                status TEXT DEFAULT 'in_progress',
                started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                submitted_at TIMESTAMP,

                FOREIGN KEY (exam_id)
                    REFERENCES exams(id) ON DELETE CASCADE,

                FOREIGN KEY (student_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # =====================================
        # STUDENT ANSWERS TABLE
        # =====================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS student_answers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                attempt_id INTEGER NOT NULL,
                question_id INTEGER NOT NULL,
                answer_text TEXT,
                awarded_marks REAL DEFAULT 0,
                evaluation_status TEXT DEFAULT 'pending',
                teacher_feedback TEXT,

                FOREIGN KEY (attempt_id)
                    REFERENCES exam_attempts(id) ON DELETE CASCADE,

                FOREIGN KEY (question_id)
                    REFERENCES questions(id) ON DELETE CASCADE,

                UNIQUE (attempt_id, question_id)
            )
        """)

        # =====================================
        # MESSAGES TABLE (teacher <-> student chat)
        # =====================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                body TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (sender_id)
                    REFERENCES users(id) ON DELETE CASCADE,

                FOREIGN KEY (receiver_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_pair
            ON messages(sender_id, receiver_id)
        """)

        # =====================================
        # SAFE DATABASE MIGRATIONS
        # For existing databases
        # =====================================

        
        migrations = {
            "exams": {
                "is_archived": "INTEGER DEFAULT 0"
            },
            "questions": {
                "question_type": "TEXT",
                "options": "TEXT",
                "explanation": "TEXT"
            },
            "student_answers": {
                "evaluation_status": "TEXT DEFAULT 'pending'",
                "teacher_feedback": "TEXT"
            }
        }


        for table_name, columns in migrations.items():

            existing_columns = [
                column["name"]
                for column in conn.execute(
                    f"PRAGMA table_info({table_name})"
                ).fetchall()
            ]

            for column_name, column_type in columns.items():

                if column_name not in existing_columns:

                    conn.execute(
                        f"ALTER TABLE {table_name} "
                        f"ADD COLUMN {column_name} {column_type}"
                    )

        # =====================================
        # DATABASE INDEXES
        # =====================================

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_exams_teacher
            ON exams(teacher_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_attempts_student
            ON exam_attempts(student_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_attempts_exam
            ON exam_attempts(exam_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_answers_attempt
            ON student_answers(attempt_id)
        """)

        # =====================================
        # COMMIT CHANGES
        # =====================================

        conn.commit()

        print("Database tables created successfully!")
        print("Database migrations completed successfully!")
        print("Exam archive feature is ready!")

    except Exception as e:

        conn.rollback()

        print("Database error:", e)

        raise

    finally:

        conn.close()
