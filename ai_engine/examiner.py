
import os
import json
from dotenv import load_dotenv
from google import genai

# Load API key from .env
load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY")

if not API_KEY:
    raise ValueError("Gemini API key not found in .env file")

client = genai.Client(api_key=API_KEY)


def generate_questions(pdf_text, num_questions=10,
                       question_type="mixed",
                       difficulty="medium"):

    if not pdf_text or not pdf_text.strip():
        raise ValueError("PDF text is empty")

    prompt = f"""
    You are an expert exam question generator.

    Generate {num_questions} exam questions using ONLY
    the study material provided below.

    Question type: {question_type}
    Difficulty: {difficulty}

    Return ONLY valid JSON in this format:

    {{
      "questions": [
        {{
          "question": "Question text",
          "type": "MCQ",
          "options": ["A", "B", "C", "D"],
          "answer": "Correct answer",
          "explanation": "Short explanation"
        }}
      ]
    }}

    For descriptive questions, use an empty options list.

    Study material:
    {pdf_text[:25000]}
    """

    response = client.models.generate_content(
        model="gemini-3.8-flash",
        contents=prompt
    )

    result = response.text.strip()

    if result.startswith("```"):
        result = result.split("\n", 1)[1]
        result = result.rsplit("```", 1)[0]

    data = json.loads(result)

    return data.get("questions", [])