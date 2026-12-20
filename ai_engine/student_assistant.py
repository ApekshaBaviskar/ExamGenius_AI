
import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types


# ==========================================
# LOAD GEMINI API CONFIGURATION
# ==========================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

load_dotenv(os.path.join(BASE_DIR, ".env"))

API_KEY = os.getenv("GEMINI_API_KEY")


# ==========================================
# GEMINI CLIENT
# (created lazily so the website still starts
#  even if the API key is missing)
# ==========================================

_client = None


def get_client():

    global _client

    if not API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY not found. Check your .env file."
        )

    if _client is None:
        _client = genai.Client(api_key=API_KEY)

    return _client


# Models are tried in order. You can override them in .env:
# GEMINI_MODELS=gemini-2.5-flash,gemini-2.0-flash
MODEL_NAMES = [
    m.strip()
    for m in os.getenv(
        "GEMINI_MODELS",
        "gemini-2.5-flash,gemini-2.5-flash-lite,gemini-2.0-flash,"
        "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.8-flash"
    ).split(",")
    if m.strip()
]


# ==========================================
# STUDENT AI ASSISTANT
# ==========================================

def generate_student_response(message, chat_history=None, student_context=None):

    if not isinstance(message, str):
        raise ValueError("Please enter a valid question.")

    message = message.strip()

    if not message:
        raise ValueError("Please enter a question.")

    if len(message) > 2000:
        raise ValueError(
            "Your question is too long. Please keep it under 2000 characters."
        )

    context_text = ""

    if isinstance(student_context, dict):
        context_text = "\n".join(
            f"{k}: {v}" for k, v in student_context.items()
        )

    # Keep only the latest conversation messages.
    history_text = ""

    if isinstance(chat_history, list):

        recent_history = chat_history[-8:]

        for item in recent_history:

            if not isinstance(item, dict):
                continue

            role = item.get("role", "")
            content = item.get("content", "")

            if role not in ["user", "assistant"]:
                continue

            if not isinstance(content, str):
                continue

            content = content.strip()[:1500]

            if content:

                speaker = (
                    "Student" if role == "user"
                    else "Assistant"
                )

                history_text += (
                    f"\n{speaker}: {content}"
                )

    # ======================================
    # STUDENT ASSISTANT PROMPT
    # ======================================

    prompt = f"""
You are ExamGenius AI, a friendly and intelligent
educational assistant for students.

YOUR RESPONSIBILITIES:

1. Answer students' academic questions.
2. Explain difficult topics in simple language.
3. Provide step-by-step solutions when needed.
4. Help students prepare for examinations.
5. Give examples to make concepts easier to understand.
6. Explain programming concepts and basic coding problems.
7. Be polite, encouraging and supportive.
8. Keep answers clear and easy to understand.
9. If a question is unclear, ask the student for clarification.
10. Never invent examination marks, results or information
    about the student's account.

ANSWER STYLE:

- Use simple English.
- Use headings and bullet points when helpful.
- Give examples where appropriate.
- Keep answers relevant to the question.
- For mathematical problems, show the working.
- For exam preparation, provide answers in a useful
  examination-writing format.

STUDENT INFORMATION:
{context_text if context_text else "Not available."}

CONVERSATION HISTORY:
{history_text if history_text else "This is a new conversation."}

STUDENT'S NEW QUESTION:
{message}

Provide a helpful answer:
"""

    # ======================================
    # GENERATE RESPONSE USING GEMINI
    # ======================================

    last_error = None

    get_client()  # raises a clear error when the key is missing

    for model in MODEL_NAMES:

        for attempt in range(2):

            try:

                print(
                    f"Student AI: Trying {model}, "
                    f"attempt {attempt + 1}"
                )

                response = get_client().models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.5,
                        max_output_tokens=1500
                    )
                )

                if not response.text:
                    raise ValueError(
                        "Gemini returned an empty response."
                    )

                answer = response.text.strip()

                if not answer:
                    raise ValueError(
                        "Gemini returned an empty answer."
                    )

                print(
                    f"Student AI response generated using {model}"
                )

                return answer

            except Exception as error:

                last_error = error

                print(
                    f"Student AI error: {repr(error)}"
                )

                if attempt == 0:
                    time.sleep(2)

    raise RuntimeError(
        "Student AI could not generate a response. "
        f"Last error: {last_error}"
    ) from last_error
