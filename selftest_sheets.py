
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

    def col_values(self, col):
        return [row[col - 1] if col - 1 < len(row) else "" for row in self.grid]

    def append_row(self, values, **kwargs):
        self.grid.append(list(values))

    def batch_update(self, updates, **kwargs):
        for u in updates:
            row, col = a1_to_rowcol(u["range"])
            while len(self.grid) < row:
                self.grid.append([""] * len(HEADER))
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
ok(ws.grid[1][1] == "Ramesh Kumar", "name in column 2")
ok(ws.grid[1][2] == "Suresh Kumar", "father in column 3")
ok(ws.grid[1][7] == "Male", "gender in column 8")
ok(ws.grid[1][8] == "15/08/1990", "dob in column 9")
ok(ws.grid[1][18] == "12, Sudama Nagar, Indore", "address in column 19")
ok(ws.grid[1][20] == "452001", "pincode in column 21")
ok(ws.grid[1][22] == "Indore", "city in column 23")
ok(ws.grid[1][23] == "Madhya Pradesh", "state in column 24")
ok(ws.grid[1][33] == "1234 5678 9012", "aadhaar in column 34")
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

print()
print("FAILED" if fails else "All sheet tests passed")
sys.exit(1 if fails else 0)
