import pymupdf
from pathlib import Path

PDF_PATH = Path("Import/NH_Data_Dictionary.pdf")

def is_metadata_table(page, table):

    if table.col_count != 3 or table.row_count < 3:
        return False

    headers = []

    for cell in table.rows[1].cells:

        if cell is None:
            headers.append("")
            continue

        text = page.get_text(
            "text",
            clip=pymupdf.Rect(cell)
        )

        headers.append(" ".join(text.split()).lower())

    return (
        "variable name" in headers[0]
        and "description" in headers[1]
        and "variable type" in headers[2]
    )



def extract_metadata(page, table, page_number, table_title):
       
    metadata_records = []

    if table.col_count !=3:
        return []

    for row_index in range(2, table.row_count):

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
        "TABLE_TITLE": table_title,
        "PAGE_NUMBER": page_number,
        "ROW_NUMBER": row_index,
        "COLUMN_NAME": values[0],
        "DESCRIPTION": values[1],
        "VARIABLE_TYPE": values[2]
        }

        metadata_records.append(metadata)
    return metadata_records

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

   

    


    for table_index, table in enumerate(tables.tables, start=1):

        headers = []

        for cell in table.rows[1].cells:

            if cell is None:
                headers.append("")
                continue

            text = page.get_text(
                "text",
                clip=pymupdf.Rect(cell)
            )

            headers.append(" ".join(text.split()).lower())
        print(headers)

        num_tables_on_page = len(tables.tables)

        title_cell = table.rows[0].cells[0]

        if title_cell is not None:
            title = page.get_text(
                "text",
                clip=pymupdf.Rect(title_cell)
            )
            title = " ".join(title.split())
        else:
            title = ""
        
        print(f"\nPage {page_number}, Table {table_index} of {num_tables_on_page}")
        print(f"{title}")
        print(f"Rows: {table.row_count}")
        print(f"Columns: {table.col_count}")


        if is_metadata_table(page, table):
            metadata_records = extract_metadata(
                page,
                table,
                page_number,
                title
            )

            for record in metadata_records:
                print(record)


    
print(f"Total tables detected: {total_tables} ")
print(f"Total pages detected: {num_page} ")
print()



doc.close()