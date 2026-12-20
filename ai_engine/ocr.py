
from pypdf import PdfReader


def extract_text_from_pdf(pdf_path):
    """
    Extract text from an uploaded PDF file.
    """

    try:
        reader = PdfReader(pdf_path)

        extracted_text = ""

        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text()

            if page_text:
                extracted_text += f"\n\nPage {page_number}:\n"
                extracted_text += page_text

        if not extracted_text.strip():
            return None

        return extracted_text.strip()

    except Exception as e:
        print("PDF Extraction Error:", e)
        return None