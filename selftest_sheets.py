
"""Tests for the write path, against an in-memory fake worksheet.

Run: python selftest_sheets.py
No network, no Google account needed.
"""

import sys

import fields, sheets

HEADER = [
    "Team Tag", "Candidate Name", "Father Name", "Mother Name", "Surname",
    "Contact No.", "Email ID", "Gender", "DOB", "DOJ", "Department", "Designation",
    "Fee Structure-Payout", "Salary In Hand", "Allowance", "Reference Name",
    "Reference Empl code", "Agency-Inhouse", "Permanent address", "Current address",
    "Pincode", "Work Location & Pincode", "City Name", "State Name",
    "Reporting Manager Name", "Reporting Manager Emp code",
    "Reporting State Head Name", "Reporting State Head Emp code", "DZH", "ZH",
    "AVP", "Opration Manager", "HOD", "Aadhar No", "Pan Card Number",
    "Bank A-c no", "Bank IFSC Code", "Bank Name", "PF deduction (Yes/No)",
    "UAN Number", "Professional Tax deduction from Salary (Yes-No)",
    "", "", "", "", "", "", "", "Remark",
]


def a1_to_rowcol(ref):
    letters = "".join(c for c in ref if c.isalpha())
    digits = int("".join(c for c in ref if c.isdigit()))
    col = 0
    for ch in letters:
        col = col * 26 + (ord(ch) - 64)
    return digits, col


class FakeWS:
    id = 0

    def __init__(self):
        self.grid = [list(HEADER)]

    def _pad(self, row):
        while len(self.grid) < row:
            self.grid.append([""] * len(HEADER))

    def col_values(self, col):
        vals = [r[col - 1] if col - 1 < len(r) else "" for r in self.grid]
        while vals and not str(vals[-1]).strip():
            vals.pop()
        return vals

    def row_values(self, row):
        if row > len(self.grid):
            return []
        vals = list(self.grid[row - 1])
        while vals and not str(vals[-1]).strip():
            vals.pop()
        return vals

    def update(self, range_name=None, values=None, **kwargs):
        start = range_name.split(":")[0]
        row = a1_to_rowcol(start)[0]
        self._pad(row)
        cells = self.grid[row - 1]
        for i, v in enumerate(values[0]):
            if len(cells) <= i:
                cells.append("")
            cells[i] = v
        return {"updatedRange": range_name}

    def batch_update(self, updates, **kwargs):
        for u in updates:
            row, col = a1_to_rowcol(u["range"])
            self._pad(row)
            row_cells = self.grid[row - 1]
            while len(row_cells) < col:
                row_cells.append("")
            row_cells[col - 1] = u["values"][0][0]

    def delete_rows(self, row):
        del self.grid[row - 1]

    def format(self, *a, **k):
        pass


ws = FakeWS()
cmap = fields.header_lookup(HEADER)

sheets.worksheet = lambda: ws
sheets.column_map = lambda: cmap
sheets.headers = lambda: HEADER
sheets.width = lambda: len(HEADER)
sheets._format_done = True

fails = 0


def ok(cond, label):
    global fails
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        fails += 1


first = fields.clean({
    "name": "RAMESH KUMAR", "father_name": "Suresh Kumar", "gender": "Male",
    "dob": "1990-08-15", "address": "12, Sudama Nagar, Indore",
    "pincode": "452001", "city": "Indore", "state": "Madhya Pradesh",
    "aadhaar_number": "123456789012",
})

row, created = sheets.save(first)
ok(created is True, "new candidate creates a row")
ok(row == 2, f"row number is 2 (got {row})")
ok(ws.grid[1][0] == "Others", "Team Tag filled with Others")
ok(ws.grid[1][1] == "Ramesh Kumar", "name in column 2")
ok(ws.grid[1][2] == "Suresh Kumar", "father in column 3")
ok(ws.grid[1][4] == "Kumar", "surname in column 5")
ok(ws.grid[1][7] == "Male", "gender in column 8")
ok(ws.grid[1][8] == "15/08/1990", "dob in column 9")
ok(ws.grid[1][18] == "12, Sudama Nagar, Indore", "address in column 19")
ok(ws.grid[1][20] == "452001", "pincode in column 21")
ok(ws.grid[1][22] == "Indore", "city in column 23")
ok(ws.grid[1][23] == "Madhya Pradesh", "state in column 24")
ok(ws.grid[1][33] == "123456789012", "aadhaar in column 34 with no spaces")
ok(ws.grid[1][10] == "", "department left blank")
ok(ws.grid[1][35] == "", "bank left blank")

# HR fills in some fields by hand
ws.grid[1][10] = "LAP"
ws.grid[1][11] = "Assistant Branch Manager"

# Same person again, but the second read missed the father's name
second = fields.clean({
    "name": "Ramesh Kumar", "father_name": "", "gender": "Male",
    "dob": "1990-08-15", "address": "12, Sudama Nagar, Indore",
    "pincode": "452001", "city": "Indore", "state": "Madhya Pradesh",
    "aadhaar_number": "1234 5678 9012",
})
row2, created2 = sheets.save(second)
ok(created2 is False, "duplicate aadhaar updates instead of appending")
ok(row2 == 2, "same row number")
ok(len(ws.grid) == 2, f"no extra row (grid has {len(ws.grid)})")
ok(ws.grid[1][2] == "Suresh Kumar", "existing father name not wiped by a blank")
ok(ws.grid[1][10] == "LAP", "HR's department untouched")
ok(ws.grid[1][11] == "Assistant Branch Manager", "HR's designation untouched")

# A corrected address does overwrite
third = dict(second)
third["address"] = "77, New Colony, Indore"
sheets.save(third)
ok(ws.grid[1][18] == "77, New Colony, Indore", "corrected address overwrites")

sheets.delete_row(2)
ok(len(ws.grid) == 1, "undo removes the row")

# ---------------------------------------------------------------------------
# Second scenario: the hiring sheet's "Others" template rows.
# ---------------------------------------------------------------------------
template = [""] * len(HEADER)
template[0] = "Others"
template[7] = "Male"
template[10] = "LAP"
template[11] = "Assistant Branch Manager"
template[30] = "Rajveer Singh Bhadoriya"

ws2 = FakeWS()
ws2.grid.append(list(template))          # row 2: placeholder, no name yet
ws2.grid.append(list(template))          # row 3: second placeholder
sheets.worksheet = lambda: ws2

female = fields.clean({
    "name": "PRIYA SHARMA", "father_name": "SHARMA MOHAN", "gender": "Female",
    "dob": "03/02/1998", "address": "5, MG Road, Indore, Madhya Pradesh - 452001",
    "pincode": "452001", "city": "Indore", "state": "Madhya Pradesh",
    "aadhaar_number": "1111 2222 3333",
})
row3, created3 = sheets.save(female)
ok(created3 is True, "template row counts as a new candidate")
ok(row3 == 2, f"filled the first 'Others' row (got {row3})")
ok(ws2.grid[1][1] == "Priya Sharma", "name written into the blank cell")
ok(ws2.grid[1][7] == "Male", "template's existing Gender left alone")
ok(ws2.grid[1][10] == "LAP", "template's Department kept")
ok(ws2.grid[1][11] == "Assistant Branch Manager", "template's Designation kept")
ok(ws2.grid[1][30] == "Rajveer Singh Bhadoriya", "template's AVP kept")
ok(ws2.grid[1][33] == "111122223333", "aadhaar written without spaces")
ok(ws2.grid[1][8] == "03/02/1998", "blank DOB filled")
ok(ws2.grid[1][20] == "452001", "blank pincode filled")
ok(len(ws2.grid) == 3, "no extra row added")

row4, created4 = sheets.save(fields.clean({
    "name": "ANIL VERMA", "father_name": "VERMA SURESH", "gender": "Male",
    "dob": "01/01/1990", "aadhaar_number": "4444 5555 6666",
}))
ok(row4 == 3, f"second candidate takes the next 'Others' row (got {row4})")

row5, created5 = sheets.save(fields.clean({
    "name": "SUNIL PATEL", "father_name": "PATEL RAMESH", "gender": "Male",
    "dob": "02/02/1992", "aadhaar_number": "7777 8888 9999",
}))
ok(row5 == 4, f"third candidate appends below when no template is left (got {row5})")
ok(len(ws2.grid) == 4, "row added only when the templates run out")

print()
print("FAILED" if fails else "All sheet tests passed")
sys.exit(1 if fails else 0)
