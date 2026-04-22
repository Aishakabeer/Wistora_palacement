from flask import Flask, render_template, request, redirect, url_for, session, Response
import sqlite3
import json
import io
import csv
import os

app = Flask(__name__)
app.secret_key = "developer_key_kerala"

def get_db():
    conn = sqlite3.connect('database.db')
    conn.row_factory = sqlite3.Row
    return conn

# INITIALIZE DATABASE
with get_db() as conn:
    # 1. Student Table
    conn.execute('''CREATE TABLE IF NOT EXISTS students (
                    id INTEGER PRIMARY KEY, 
                    name TEXT, email TEXT, phone TEXT,
                    score INTEGER, status TEXT DEFAULT 'Pending',
                    answers_json TEXT)''')
    
    # 2. Questions Table
    conn.execute('''CREATE TABLE IF NOT EXISTS questions (
                    id INTEGER PRIMARY KEY, type TEXT, question_text TEXT, 
                    opt_a TEXT, opt_b TEXT, opt_c TEXT, opt_d TEXT, 
                    correct_ans TEXT)''')
    
    # 3. Users Table
    conn.execute('CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT, password TEXT, role TEXT)')
    
    admin_exists = conn.execute('SELECT * FROM users WHERE role="admin"').fetchone()
    if not admin_exists:
        conn.execute('INSERT INTO users (username, password, role) VALUES (?, ?, ?)', ("admin", "admin123", "admin"))

# --- AUTHENTICATION ---

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = request.form.get('username')
        pw = request.form.get('password')
        with get_db() as conn:
            u = conn.execute('SELECT * FROM users WHERE username=? AND password=?', (user, pw)).fetchone()
        if u:
            session['user'] = u['username']
            session['role'] = u['role']
            if u['role'] == 'admin':
                return redirect(url_for('admin'))
            return redirect(url_for('staff'))
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# --- STUDENT EXAM ROUTES ---

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/start_exam', methods=['POST'])
def start_exam():
    # Matching the form names in your index.html
    name = request.form.get('student_name')
    email = request.form.get('student_email')
    phone = request.form.get('student_phone')
    
    with get_db() as conn:
        cursor = conn.execute('INSERT INTO students (name, email, phone) VALUES (?, ?, ?)', (name, email, phone))
        session['student_id'] = cursor.lastrowid
        session['student_name'] = name # Stored for the success page
        
    return redirect(url_for('exam'))

@app.route('/exam')
def exam():
    if not session.get('student_id'): return redirect(url_for('index'))
    with get_db() as conn:
        questions = conn.execute('SELECT * FROM questions').fetchall()
    return render_template('exam.html', questions=questions)

@app.route('/submit_exam', methods=['POST'])
def submit_exam():
    student_id = session.get('student_id')
    student_name = session.get('student_name', 'Candidate')
    
    if not student_id: return redirect(url_for('index'))
    
    total_score, responses = 0, {}
    
    with get_db() as conn:
        questions = conn.execute('SELECT * FROM questions').fetchall()
        for q in questions:
            user_ans = request.form.get(f'ans_{q["id"]}', '').strip()
            responses[str(q['id'])] = user_ans
            
            # Scoring Logic
            if q['type'] == 'mock':
                if user_ans.upper() == q['correct_ans'].strip().upper(): 
                    total_score += 2
            else:
                # Coding questions (Exact match auto-score, or manual review later)
                if user_ans == q['correct_ans'].strip(): 
                    total_score += 10

        conn.execute('UPDATE students SET score=?, status="Submitted", answers_json=? WHERE id=?', 
                     (total_score, json.dumps(responses), student_id))
    
    # Clear student session after submission
    session.pop('student_id', None)
    
    return render_template('submit_success.html', 
                           student_name=student_name, 
                           student_id=student_id)

# --- STAFF/ADMIN ROUTES ---

@app.route('/admin')
def admin():
    if session.get('role') != 'admin': return redirect(url_for('login'))
    with get_db() as conn:
        staffs = conn.execute('SELECT * FROM users WHERE role="staff"').fetchall()
    return render_template('admin.html', staff_list=staffs)

@app.route('/staff')
def staff():
    if 'user' not in session: return redirect(url_for('login'))
    with get_db() as conn:
        students = conn.execute('SELECT * FROM students').fetchall()
        questions = conn.execute('SELECT * FROM questions').fetchall()
    return render_template('staff.html', students=students, questions=questions)

@app.route('/view_results')
def view_results():
    if 'user' not in session: return redirect(url_for('login'))
    with get_db() as conn:
        results = conn.execute('SELECT * FROM students ORDER BY score DESC').fetchall()
    return render_template('results.html', results=results)

@app.route('/view_answers/<int:sid>')
def view_answers(sid):
    if 'user' not in session: return redirect(url_for('login'))
    with get_db() as conn:
        student = conn.execute('SELECT * FROM students WHERE id=?', (sid,)).fetchone()
        questions = conn.execute('SELECT * FROM questions').fetchall()
        user_answers = json.loads(student['answers_json']) if student['answers_json'] else {}
    return render_template('view_answers.html', student=student, questions=questions, answers=user_answers)

@app.route('/download_results')
def download_results():
    if 'user' not in session: return redirect(url_for('login'))
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Rank', 'Name', 'Phone', 'Email', 'Score', 'Status'])
    with get_db() as conn:
        results = conn.execute('SELECT * FROM students ORDER BY score DESC').fetchall()
        for i, row in enumerate(results):
            writer.writerow([i+1, row['name'], row['phone'], row['email'], row['score'], row['status']])
    output.seek(0)
    return Response(output.getvalue(), mimetype="text/csv", headers={"Content-disposition": "attachment; filename=results.csv"})

@app.route('/add_staff', methods=['POST'])
def add_staff():
    if session.get('role') != 'admin': return "Unauthorized", 403
    u, p = request.form.get('u'), request.form.get('p')
    with get_db() as conn:
        conn.execute('INSERT INTO users (username, password, role) VALUES (?, ?, ?)', (u, p, 'staff'))
    return redirect(url_for('admin'))

@app.route('/add_question', methods=['POST'])
def add_question():
    if 'user' not in session: return redirect(url_for('login'))
    f = request.form
    with get_db() as conn:
        conn.execute('INSERT INTO questions (type, question_text, opt_a, opt_b, opt_c, opt_d, correct_ans) VALUES (?,?,?,?,?,?,?)', 
                     (f['type'], f['q_text'], f.get('a'), f.get('b'), f.get('c'), f.get('d'), f['correct']))
    return redirect(url_for('staff'))

@app.route('/update_marks/<int:sid>', methods=['POST'])
def update_marks(sid):
    if 'user' not in session: return redirect(url_for('login'))
    new_score = request.form.get('manual_score')
    with get_db() as conn:
        conn.execute('UPDATE students SET score = ?, status = "Marked" WHERE id = ?', (new_score, sid))
    return redirect(url_for('view_results'))

if __name__ == '__main__':
    # Use the port assigned by the cloud, or 5000 for local testing
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)