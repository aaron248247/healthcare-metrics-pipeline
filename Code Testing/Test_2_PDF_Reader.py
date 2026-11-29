import pymupdf
from pathlib import Path

PDF_PATH = Path("Import/NH_Data_Dictionary.pdf")


doc = pymupdf.open(PDF_PATH) # open a document
name = PDF_PATH.name

num_page = 0
total_tables = 0
for page_number, page in enumerate(doc, start=1):
    
    tables = page.find_tables(strategy="lines_strict")
    number_of_tables = len(tables.tables)
    print(f"Page {page_number}: {number_of_tables} table(s)")
    num_page = num_page + 1
    total_tables += number_of_tables



    if page_number == 8 and number_of_tables > 0:

        table = tables.tables[0]
        rows = table.extract()

        print("\nTABLE DIMENSIONS:")
        print(f"Rows: {table.row_count}")
        print(f"Columns: {table.col_count}")

        metadata_records = []

        for row_index in range(2, 5):

            values = []

            for column_index in range(3):

                cell = table.rows[row_index].cells[column_index]
                if cell is not None:
                    direct_text = page.get_text(
                        "text",
                        clip=pymupdf.Rect(cell)
                    )
                else:
                    direct_text = ""

                cleaned_text = " ".join(direct_text.split())

                values.append(cleaned_text)

            metadata = {
            "PAGE_NUMBER": page_number,
            "ROW_NUMBER": row_index,
            "COLUMN_NAME": values[0],
            "DESCRIPTION": values[1],
            "VARIABLE_TYPE": values[2]
            }

            metadata_records.append(metadata)

            print(f"ROW: {row_index}")
            print(metadata)
            print()   

        print("\nCOMPLETE METADATA COLLECTION:")
        for record in metadata_records:
            print(record)

    
print(f"Total tables detected: {total_tables} ")
print(f"Total pages detected: {num_page} ")
print()



doc.close()