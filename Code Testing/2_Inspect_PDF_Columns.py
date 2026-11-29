
import pdfplumber
from pathlib import Path

PDF_PATH = Path("Import/NH_Data_Dictionary.pdf")

with pdfplumber.open(PDF_PATH) as pdf:

    # Page 5 in the PDF (zero-based index 4)
    page = pdf.pages[4]

    print(f"Page width: {page.width}")
    print(f"Page height: {page.height}")

    words = page.extract_words(
        x_tolerance=2,
        y_tolerance=3
    )

    # Show the positions of column headers
    for word in words:
        if (
            "PDC" in word["text"]
            or "Filename" in word["text"]
            or "Description" in word["text"]
        ):
            print(
                f"Text: {word['text']:<25} "
                f"x0={word['x0']:.1f} "
                f"x1={word['x1']:.1f} "
                f"top={word['top']:.1f}"
            )
