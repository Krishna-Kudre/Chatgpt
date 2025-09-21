from flask import Flask, render_template, request, jsonify, send_file
import sqlite3
import qrcode
import os
from datetime import datetime
import pandas as pd

app = Flask(__name__)
DB = "attendance.db"

# --------------------- DATABASE ---------------------
def create_tables(): 
    conn = sqlite3.connect(DB)
    cursor = conn.cursor()

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS students (
        student_id INTEGER PRIMARY KEY AUTOINCREMENT,
        roll_number TEXT UNIQUE,
        name TEXT
    )
    ''')

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS attendance (
        attendance_id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER,
        date TEXT,
        status TEXT,
        FOREIGN KEY(student_id) REFERENCES students(student_id)
    )
    ''')

    

    # ✅ Add class_name column if it doesn’t exist
    try:
        cursor.execute("ALTER TABLE students ADD COLUMN class_name TEXT")
    except sqlite3.OperationalError:
        pass  # column already exists

    conn.commit()
    conn.close()



def mark_all_absent():
    today = datetime.now().strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB)
    cursor = conn.cursor()

    # Get all students
    cursor.execute("SELECT student_id FROM students")
    students = cursor.fetchall()

    for (student_id,) in students:
        # Check if attendance already exists
        cursor.execute(
            "SELECT * FROM attendance WHERE student_id=? AND date=?",
            (student_id, today)
        )
        if not cursor.fetchone():
            # Mark absent by default
            cursor.execute(
                "INSERT INTO attendance (student_id, date, status) VALUES (?, ?, ?)",
                (student_id, today, "Absent")
            )

    conn.commit()
    conn.close()



create_tables()

# --------------------- STUDENT & QR ---------------------
def generate_qr(roll_number, name, class_name):
    # QR data now includes class_name
    data = f"{roll_number}|{name}|{class_name}"
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill='black', back_color='white')
    
    folder = "static/qr_codes"
    if not os.path.exists(folder):
        os.makedirs(folder)
    
# Make filename safe by replacing spaces in name with underscores
    safe_name = name.replace(" ", "_")
    filename = f"{folder}/qr_{roll_number}_{safe_name}.png"
    img.save(filename)
    return filename



@app.route("/add_student", methods=["GET", "POST"])
def add_student():
    message = ""
    qr_file = None
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Get all existing classes for dropdown
    cursor.execute("SELECT DISTINCT class_name FROM students ORDER BY class_name")
    classes = [row["class_name"] for row in cursor.fetchall()]

    if request.method == "POST":
        roll_number = request.form["roll_number"]
        name = request.form["name"]
        class_name = request.form["class_name"]
        try:
            cursor.execute("INSERT INTO students (roll_number, name, class_name) VALUES (?,?,?)",
                           (roll_number, name, class_name))
            conn.commit()
            qr_file = generate_qr(roll_number, name, class_name)
            message = f"Student {name} added successfully!"
            # Refresh classes in case a new class was added
            cursor.execute("SELECT DISTINCT class_name FROM students ORDER BY class_name")
            classes = [row["class_name"] for row in cursor.fetchall()]
        except sqlite3.IntegrityError:
            message = "Roll number already exists!"

    conn.close()
    return render_template("add_student.html", message=message, qr_file=qr_file, classes=classes)






# --------------------- SCAN ATTENDANCE ---------------------
@app.route('/scan_attendance_page')
def scan_page():
    mark_all_absent()  # mark everyone absent before scanning starts
    return render_template("scan_attendance.html")

@app.route('/scan_attendance', methods=['POST'])
def scan_attendance():
    data = request.json['qr_data']  # Expecting "roll_number|name|class_name"
    try:
        roll_number, name, class_name = data.split("|")
    except ValueError:
        return jsonify({"message": "❌ Invalid QR code format!"})

    today = datetime.now().strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB)
    cursor = conn.cursor()

    # Find student by roll number and class
    cursor.execute("SELECT student_id FROM students WHERE roll_number=? AND class_name=?", 
                   (roll_number, class_name))
    student = cursor.fetchone()

    if student:
        student_id = student[0]

        # Update status to Present
        cursor.execute(
            "UPDATE attendance SET status=? WHERE student_id=? AND date=?",
            ("Present", student_id, today)
        )
        conn.commit()
        msg = f"✅ Attendance marked for {name} ({class_name})"
    else:
        msg = f"⚠️ Student {name} ({class_name}) not found"

    conn.close()
    return jsonify({"message": msg})


# --------------------- REPORT ---------------------
@app.route('/report')
def report():
    conn = sqlite3.connect(DB)
    df = pd.read_sql_query('''
        SELECT s.roll_number, s.name, s.class_name, a.date, a.status
        FROM students s
        LEFT JOIN attendance a ON s.student_id = a.student_id
        ORDER BY s.class_name, s.roll_number, a.date
    ''', conn)
    conn.close()

    csv_file = "attendance_report.csv"
    df.to_csv(csv_file, index=False)
    return send_file(csv_file, as_attachment=True)


# --------------------- HOME PAGE ---------------------
@app.route('/')
def home():
    return render_template("index.html")

from flask import redirect, url_for

@app.route("/delete_student/<int:student_id>", methods=["POST"])
def delete_student(student_id):
    conn = sqlite3.connect(DB)
    cursor = conn.cursor()

    cursor.execute("DELETE FROM attendance WHERE student_id=?", (student_id,))
    cursor.execute("DELETE FROM students WHERE student_id=?", (student_id,))
    conn.commit()
    conn.close()

    return redirect(url_for("manage_students"))  # ← reload the page



@app.route("/manage_students")
def manage_students():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Fetch students grouped by class
    cursor.execute("SELECT * FROM students ORDER BY class_name, roll_number")
    students = cursor.fetchall()
    conn.close()

    # Organize by class
    grouped = {}
    for s in students:
        cls = s["class_name"] if s["class_name"] else "Unassigned"
        grouped.setdefault(cls, []).append(s)

    return render_template("manage_students.html", grouped=grouped)

@app.route("/manual_attendance", methods=["GET", "POST"])
def manual_attendance():
    message = ""
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Fetch all students ordered by class
    cursor.execute("SELECT * FROM students ORDER BY class_name, roll_number")
    students = cursor.fetchall()

    # Fetch unique class list
    cursor.execute("SELECT DISTINCT class_name FROM students ORDER BY class_name")
    classes = [row["class_name"] for row in cursor.fetchall()]

    if request.method == "POST":
        # Get list of student IDs (as string or list depending on submission)
        student_ids = request.form.getlist("student_ids")  # <- returns list even for multiple selection
        today = datetime.now().strftime("%Y-%m-%d")

        for student_id in student_ids:
            # Check if attendance already exists
            cursor.execute("SELECT * FROM attendance WHERE student_id=? AND date=?", (student_id, today))
            existing = cursor.fetchone()

            if existing:
                cursor.execute("UPDATE attendance SET status=? WHERE student_id=? AND date=?",
                               ("Present", student_id, today))
            else:
                cursor.execute("INSERT INTO attendance (student_id, date, status) VALUES (?, ?, ?)",
                               (student_id, today, "Present"))

        conn.commit()
        message = f"✅ Attendance marked Present for {len(student_ids)} student(s)!"

    conn.close()
    return render_template("manual_attendance.html", students=students, classes=classes, message=message)






# --------------------- RUN APP ---------------------
if __name__ == "__main__":
    app.run(debug=True)
