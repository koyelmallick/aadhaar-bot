"""Offline tests for the pure helpers. Run: python selftest.py"""

from __future__ import annotations

import sys

import fields

FAILS = 0


def ok(condition: bool, label: str) -> None:
    global FAILS
    if condition:
        print(f"  PASS  {label}")
    else:
        FAILS += 1
        print(f"  FAIL  {label}")


print("Aadhaar number")
ok(fields.normalize_aadhaar("1234 5678 9012") == "123456789012", "spaces stripped")
ok(fields.normalize_aadhaar("123456789012") == "123456789012", "plain 12 digits")
ok(fields.normalize_aadhaar("1234-5678-9012") == "123456789012", "dashes stripped")
ok(fields.normalize_aadhaar("1234 5678 90") == "", "too short is rejected")
ok(fields.normalize_aadhaar("") == "", "empty")
ok(fields.aadhaar_key("1234 5678 9012") == "123456789012", "duplicate key is digits only")

print("Name, father, surname")
ok(
    fields.split_name("Gopalkumar Gemabhai Kotar", "Kotar Gemabhai")
    == ("Gopalkumar Gemabhai Kotar", "Gemabhai Kotar", "Kotar"),
    "father's surname moved to the end",
)
ok(
    fields.split_name("KUMAR RAMESH", "KUMAR SURESH")
    == ("Ramesh Kumar", "Suresh Kumar", "Kumar"),
    "surname-first card reordered",
)
ok(
    fields.split_name("Ramesh Kumar", "Suresh Kumar")
    == ("Ramesh Kumar", "Suresh Kumar", "Kumar"),
    "already correct stays put",
)
ok(
    fields.split_name("Ramesh", "Suresh") == ("Ramesh", "Suresh", ""),
    "nothing shared -> no surname invented",
)
ok(
    fields.split_name("Rajveer Singh Bhadoriya", "")
    == ("Rajveer Singh Bhadoriya", "", ""),
    "no father name -> untouched",
)
ok(
    fields.split_name("R RAMESH", "R SURESH") == ("R Ramesh", "R Suresh", ""),
    "single letter is an initial, not a surname",
)

print("Date of birth")
ok(fields.normalize_dob("15/08/1990") == "15/08/1990", "DD/MM/YYYY unchanged")
ok(fields.normalize_dob("1990-08-15") == "15/08/1990", "ISO to DD/MM/YYYY")
ok(fields.normalize_dob("5-8-1990") == "05/08/1990", "single digits padded")
ok(fields.normalize_dob("1990") == "1990", "year of birth kept")
ok(fields.normalize_dob("") == "", "empty")

print("Gender / text")
ok(fields.normalize_gender("Male") == "Male", "Male")
ok(fields.normalize_gender("FEMALE") == "Female", "FEMALE")
ok(fields.normalize_gender("Transgender") == "Transgender", "Transgender")
ok(fields.normalize_gender("") == "", "empty")
ok(fields.titlecase_if_shouting("RAMESH KUMAR") == "Ramesh Kumar", "caps name prettied")
ok(fields.titlecase_if_shouting("Ramesh Kumar") == "Ramesh Kumar", "mixed case untouched")
ok(fields.normalize_text("A-1,  Sudama\nNagar") == "A-1, Sudama Nagar", "address flattened")

print("Pincode")
ok(fields.normalize_pincode("452001") == "452001", "6 digits")
ok(fields.normalize_pincode("") == "", "empty")

print("Headers from the real hiring file")
real_headers = [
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
    "2 References from Previous organization", "", "", "",
    "2 Personal References (Blood Relation)", "", "", "Remark",
]
cmap = fields.header_lookup(real_headers)
ok(cmap["team_tag"] == 1, "Team Tag -> column 1")
ok(cmap["name"] == 2, "Candidate Name -> column 2")
ok(cmap["father_name"] == 3, "Father Name -> column 3")
ok(cmap["surname"] == 5, "Surname -> column 5")
ok(cmap["gender"] == 8, "Gender -> column 8")
ok(cmap["dob"] == 9, "DOB -> column 9")
ok(cmap["address"] == 19, "Permanent address -> column 19")
ok(cmap["pincode"] == 21, "Pincode -> column 21")
ok(cmap["city"] == 23, "City Name -> column 23")
ok(cmap["state"] == 24, "State Name -> column 24")
ok(cmap["aadhaar_number"] == 34, "Aadhar No -> column 34")

print("Row building")
values = fields.clean(
    {
        "name": "RAMESH KUMAR",
        "father_name": "Suresh Kumar",
        "gender": "Male",
        "dob": "1990-08-15",
        "address": "12, Sudama Nagar,\nIndore",
        "pincode": "452001",
        "city": "Indore",
        "state": "Madhya Pradesh",
        "aadhaar_number": "123456789012",
    }
)
row = fields.build_row(values, cmap, len(real_headers))
ok(len(row) == 49, "row has 49 cells")
ok(row[0] == "Others", "Team Tag filled with Others")
ok(row[1] == "Ramesh Kumar", "name lands in Candidate Name")
ok(row[4] == "Kumar", "surname lands in Surname")
ok(row[8] == "15/08/1990", "DOB lands in DOB")
ok(row[18] == "12, Sudama Nagar, Indore", "address lands in Permanent address")
ok(row[33] == "123456789012", "Aadhaar lands in Aadhar No, no spaces")
ok(row[10] == "", "other cells left empty")

print("Masking")
ok(fields.mask_aadhaar("1234 5678 9012") == "XXXX XXXX 9012", "mask keeps last 4")

print()
if FAILS:
    print(f"{FAILS} test(s) failed")
    sys.exit(1)
print("All tests passed")
