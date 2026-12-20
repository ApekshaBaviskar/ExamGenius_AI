
import os
from pypdf import PdfReader

pdf_path = os.path.join("uploads", "sample.pdf")

print("Checking PDF path:", os.path.abspath(pdf_path))

if not os.path.exists(pdf_path):
    print("ERROR: PDF file not found!")
else:
    try:
        reader = PdfReader(pdf_path)

        print("PDF opened successfully!")
        print("Total pages:", len(reader.pages))

        for i, page in enumerate(reader.pages, start=1):
            text = page.extract_text()

            print(f"\n--- Page {i} ---")

            if text:
                print(text[:1000])
            else:
                print("No selectable text found on this page.")

    except Exception as e:
        print("ERROR:", repr(e))