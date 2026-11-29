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
    if page_number == 8 and number_of_tables >0:
        table = tables.tables[0]
        rows = table.extract()
        for row in rows[2:5]:

            column_name = row[0].replace('\n',' ')
            description = row[1].replace('\n',' ')
            variable_type = row[2].replace('\n',' ')

            print()
            print("\nTABLE DIMENSIONS:")
            print(f"Rows: {table.row_count}")
            print(f"Columns: {table.col_count}")

            print("\nFIRST SIX CELLS:")
            for cell in table.cells[:6]:
                print(cell)

            cell = table.cells[6]

            text = page.get_text(
                "text",
                clip=pymupdf.Rect(cell)
            )

            print("\nDIRECT CELL TEXT:")
            print(text)


            print()
            print(f"COLUMN NAME: {column_name}")
            print(f"DESCRIPTION: {description}")
            print(f"VARIABLE TYPE: {variable_type}")
            print()


    
print(f"Total tables detected: {total_tables} ")
print(f"Total pages detected: {num_page} ")
print()
print("TABLE.EXTRACT():", rows[2][0])
print("DIRECT TEXT:", text)



doc.close()