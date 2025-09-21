import sqlite3
from werkzeug.security import generate_password_hash

DB = "attendance.db"
conn = sqlite3.connect(DB)
cursor = conn.cursor()

# List of teachers you want to create
teachers = [
    {"username": "teacher1", "password": "pass1"},
    {"username": "teacher2", "password": "pass2"},
    {"username": "teacher3", "password": "pass3"}
]

for t in teachers:
    hashed = generate_password_hash(t["password"])
    try:
        cursor.execute("INSERT INTO teachers (username, password) VALUES (?, ?)", (t["username"], hashed))
        print(f"✅ Created: {t['username']}")
    except sqlite3.IntegrityError:
        print(f"⚠️ Username already exists: {t['username']}")

conn.commit()
conn.close()
