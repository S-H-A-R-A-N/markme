"""
database.py
-----------
SQLite production database for MarkMe Student Portal.
Handles schema creation, migrations, and all CRUD operations.
"""

import os
import sqlite3
import uuid
import logging
from datetime import datetime, date, timedelta
from contextlib import contextmanager

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(__file__), "markme.db")

# ─────────────────────── SCHEMA ──────────────────────────────────────────────

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS students (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    reg_no      TEXT UNIQUE NOT NULL,
    dept        TEXT NOT NULL,
    year        INTEGER NOT NULL,
    section     TEXT DEFAULT 'A',
    email       TEXT UNIQUE,
    google_id   TEXT,
    face_enrolled INTEGER DEFAULT 0,
    photo_path  TEXT,
    created_at  TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS subjects (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    code        TEXT NOT NULL,
    faculty     TEXT NOT NULL,
    dept        TEXT NOT NULL,
    year        INTEGER NOT NULL,
    section     TEXT DEFAULT 'A',
    total_hours INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS classes (
    id              TEXT PRIMARY KEY,
    subject_id      TEXT NOT NULL,
    room_no         TEXT NOT NULL,
    beacon_uuid     TEXT NOT NULL,
    rssi_threshold  INTEGER DEFAULT -70,
    class_date      TEXT NOT NULL,
    start_time      TEXT NOT NULL,
    end_time        TEXT NOT NULL,
    created_at      TEXT DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (subject_id) REFERENCES subjects(id)
);

CREATE TABLE IF NOT EXISTS attendance (
    id                TEXT PRIMARY KEY,
    student_id        TEXT NOT NULL,
    class_id          TEXT NOT NULL,
    class_date        TEXT NOT NULL,
    marked_time       TEXT NOT NULL,
    status            TEXT DEFAULT 'present' CHECK(status IN ('present','absent','od','leave')),
    beacon_verified   INTEGER DEFAULT 0,
    face_verified     INTEGER DEFAULT 0,
    face_confidence   REAL DEFAULT 0.0,
    liveness_score    REAL DEFAULT 0.0,
    beacon_uuid       TEXT,
    rssi              INTEGER DEFAULT 0,
    device_info       TEXT,
    created_at        TEXT DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (class_id)   REFERENCES classes(id),
    UNIQUE (student_id, class_id)
);

CREATE TABLE IF NOT EXISTS leave_requests (
    id          TEXT PRIMARY KEY,
    student_id  TEXT NOT NULL,
    req_type    TEXT DEFAULT 'leave' CHECK(req_type IN ('leave','od')),
    from_date   TEXT NOT NULL,
    to_date     TEXT NOT NULL,
    reason      TEXT,
    event_name  TEXT,
    venue       TEXT,
    status      TEXT DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
    created_at  TEXT DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (student_id) REFERENCES students(id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id          TEXT PRIMARY KEY,
    student_id  TEXT,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    type        TEXT DEFAULT 'info' CHECK(type IN ('info','warning','success','danger')),
    is_read     INTEGER DEFAULT 0,
    created_at  TEXT DEFAULT (datetime('now','localtime'))
);

-- Indexes for frequent queries
CREATE INDEX IF NOT EXISTS idx_attendance_student   ON attendance(student_id);
CREATE INDEX IF NOT EXISTS idx_attendance_date      ON attendance(class_date);
CREATE INDEX IF NOT EXISTS idx_attendance_class     ON attendance(class_id);
CREATE INDEX IF NOT EXISTS idx_classes_date         ON classes(class_date);
CREATE INDEX IF NOT EXISTS idx_classes_beacon       ON classes(beacon_uuid);
"""

# ─────────────────────── CONNECTION ──────────────────────────────────────────

@contextmanager
def get_db():
    """Context manager that yields a connected SQLite connection with row factory."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    """Create all tables and seed demo data if the DB is fresh."""
    with get_db() as conn:
        conn.executescript(SCHEMA_SQL)
        logger.info("Database initialised at %s", DB_PATH)
        _seed_demo_data(conn)


# ─────────────────────── SEED DATA ───────────────────────────────────────────

def _seed_demo_data(conn: sqlite3.Connection):
    """Insert demo subjects, classes and notifications if tables are empty."""
    count = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
    if count > 0:
        return  # Already seeded

    depts = ["CSE", "IT", "ECE", "MECH", "AIDS", "BME"]
    subjects = []
    classes = []
    
    today = date.today().isoformat()
    
    sub_templates = [
        ("ML", "Machine Learning", "CS301", "Dr. Arun Kumar", 60),
        ("BDA", "Big Data Analytics", "CS302", "Dr. Priya Sharma", 60),
        ("DIS", "Data Information and Security", "CS303", "Prof. Meena Rao", 45),
        ("DV", "Data Visualization", "CS304", "Dr. Ramesh Nair", 45),
        ("CC", "Cloud Computing", "CS305", "Prof. Sunita Verma", 45),
        ("SMM", "Social Media Marketing", "CS306", "Prof. Rajesh K.", 45)
    ]
    
    class_templates = [
        ("ML", "Room 405", "0000FEAA-0000-1000-8000-00805F9B34FB", "09:00", "10:00"),
        ("BDA", "Room 302", "0000FEAB-0000-1000-8000-00805F9B34FB", "10:00", "11:00"),
        ("DIS", "Room 201", "0000FEAC-0000-1000-8000-00805F9B34FB", "11:00", "12:00"),
        ("DV", "Room 101", "0000FEAD-0000-1000-8000-00805F9B34FB", "13:00", "14:00"),
        ("CC", "Room 303", "0000FEAE-0000-1000-8000-00805F9B34FB", "14:00", "15:00"),
        ("SMM", "Room 205", "0000FEAF-0000-1000-8000-00805F9B34FB", "15:00", "16:00")
    ]
    
    for dept in depts:
        for year in [1, 2, 3, 4]:
            for key, name, code, faculty, hours in sub_templates:
                sub_id = f"subj-{dept}-{year}-{key}".lower()
                subjects.append((sub_id, name, f"{code}-{dept}", faculty, dept, year, "A", hours))
                
            for key, room, beacon, start, end in class_templates:
                sub_id = f"subj-{dept}-{year}-{key}".lower()
                cls_id = f"cls-{dept}-{year}-{key}".lower()
                classes.append((cls_id, sub_id, room, beacon, -70, today, start, end))

    conn.executemany(
        "INSERT OR IGNORE INTO subjects VALUES (?,?,?,?,?,?,?,?)", subjects
    )
    conn.executemany(
        "INSERT OR IGNORE INTO classes VALUES (?,?,?,?,?,?,?,?,datetime('now','localtime'))", classes
    )

    notifs = [
        ("notif-001", None, "Welcome to MarkMe!", "AI-powered attendance is now active.", "success", 0),
        ("notif-002", None, "Attendance Reminder", "Don't forget to mark attendance for today's classes.", "info", 0),
    ]
    conn.executemany(
        "INSERT OR IGNORE INTO notifications(id,student_id,title,body,type,is_read) VALUES (?,?,?,?,?,?)", notifs
    )
    logger.info("Demo data seeded.")


# ─────────────────────── STUDENT CRUD ────────────────────────────────────────

def upsert_student(name, reg_no, dept, year, section, email, google_id=None) -> str:
    """Insert or update a student. Returns student id."""
    with get_db() as conn:
        existing = conn.execute(
            "SELECT id FROM students WHERE reg_no=? OR email=?", (reg_no, email)
        ).fetchone()
        if existing:
            student_id = existing["id"]
            conn.execute(
                "UPDATE students SET name=?,dept=?,year=?,section=?,email=?,google_id=? WHERE id=?",
                (name, dept, year, section, email, google_id, student_id)
            )
        else:
            student_id = "stu-" + uuid.uuid4().hex[:8]
            conn.execute(
                "INSERT INTO students(id,name,reg_no,dept,year,section,email,google_id) VALUES (?,?,?,?,?,?,?,?)",
                (student_id, name, reg_no, dept, year, section, email, google_id)
            )
        return student_id


def get_student(student_id: str) -> dict | None:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM students WHERE id=?", (student_id,)).fetchone()
        return dict(row) if row else None


def get_student_by_reg(reg_no: str) -> dict | None:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM students WHERE reg_no=?", (reg_no,)).fetchone()
        return dict(row) if row else None


def mark_face_enrolled(student_id: str):
    with get_db() as conn:
        conn.execute("UPDATE students SET face_enrolled=1 WHERE id=?", (student_id,))


# ─────────────────────── CLASS QUERIES ───────────────────────────────────────

def get_classes_for_date(class_date: str, dept: str = None, year: int = None, student_id: str = None) -> list:
    with get_db() as conn:
        query = """
            SELECT c.*, s.name as subject_name, s.code, s.faculty
            FROM classes c
            JOIN subjects s ON c.subject_id = s.id
            WHERE c.class_date = ?
        """
        params = [class_date]
        if dept:
            query += " AND s.dept = ?"
            params.append(dept)
        if year:
            query += " AND s.year = ?"
            params.append(year)
        query += " ORDER BY c.start_time"
        rows = conn.execute(query, params).fetchall()
        classes = [dict(r) for r in rows]
        
        # Check attendance for each class if student_id is provided
        for cls in classes:
            if student_id:
                att = conn.execute(
                    "SELECT 1 FROM attendance WHERE student_id=? AND class_id=? AND status='present'",
                    (student_id, cls["id"])
                ).fetchone()
                cls["attended"] = (att is not None)
            else:
                cls["attended"] = False
                
        return classes


def get_class_by_beacon(beacon_uuid: str, class_date: str) -> dict | None:
    with get_db() as conn:
        row = conn.execute(
            """SELECT c.*, s.name as subject_name, s.code, s.faculty
               FROM classes c JOIN subjects s ON c.subject_id=s.id
               WHERE c.beacon_uuid=? AND c.class_date=?""",
            (beacon_uuid, class_date)
        ).fetchone()
        return dict(row) if row else None


def get_all_subjects(dept: str = None) -> list:
    with get_db() as conn:
        if dept:
            rows = conn.execute("SELECT * FROM subjects WHERE dept=?", (dept,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM subjects").fetchall()
        return [dict(r) for r in rows]


# ─────────────────────── ATTENDANCE CRUD ─────────────────────────────────────

def mark_attendance(student_id, class_id, class_date, beacon_uuid,
                    face_confidence, liveness_score, rssi, device_info=None) -> dict:
    """
    Insert attendance record. Raises ValueError if already marked.
    Returns the created attendance dict.
    """
    with get_db() as conn:
        existing = conn.execute(
            "SELECT id FROM attendance WHERE student_id=? AND class_id=?",
            (student_id, class_id)
        ).fetchone()
        if existing:
            raise ValueError("Attendance already marked for this class.")

        att_id = "att-" + uuid.uuid4().hex[:10]
        now    = datetime.now().strftime("%H:%M:%S")
        conn.execute(
            """INSERT INTO attendance
               (id,student_id,class_id,class_date,marked_time,status,
                beacon_verified,face_verified,face_confidence,liveness_score,
                beacon_uuid,rssi,device_info)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (att_id, student_id, class_id, class_date, now,
             "present", 1, 1, face_confidence, liveness_score,
             beacon_uuid, rssi, device_info)
        )
        # Push a success notification
        conn.execute(
            """INSERT INTO notifications(id,student_id,title,body,type)
               VALUES (?,?,?,?,?)""",
            ("notif-" + uuid.uuid4().hex[:8], student_id,
             "Attendance Marked ✅",
             f"Your attendance was marked successfully at {now}.",
             "success")
        )
        return {"id": att_id, "time": now, "status": "present"}


def get_attendance_for_student(student_id: str, month: str = None) -> list:
    """
    Returns attendance records for a student.
    month: 'YYYY-MM' to filter, or None for all.
    """
    with get_db() as conn:
        if month:
            rows = conn.execute(
                """SELECT a.*, s.name as subject_name, c.room_no, c.start_time,
                          sb.faculty
                   FROM attendance a
                   JOIN classes c  ON a.class_id  = c.id
                   JOIN subjects sb ON c.subject_id = sb.id
                   JOIN students s  ON a.student_id = s.id
                   WHERE a.student_id=? AND strftime('%Y-%m', a.class_date)=?
                   ORDER BY a.class_date DESC, a.marked_time DESC""",
                (student_id, month)
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT a.*, sb.name as subject_name, c.room_no, c.start_time,
                          sb.faculty
                   FROM attendance a
                   JOIN classes c  ON a.class_id  = c.id
                   JOIN subjects sb ON c.subject_id = sb.id
                   WHERE a.student_id=?
                   ORDER BY a.class_date DESC, a.marked_time DESC""",
                (student_id,)
            ).fetchall()
        return [dict(r) for r in rows]


def get_attendance_for_class(class_id: str, class_date: str) -> list:
    """Returns all attendance records for a specific class ID and date."""
    with get_db() as conn:
        query = """
            SELECT a.id, a.student_id, a.status, a.marked_time, a.class_date,
                   s.name as student_name, s.reg_no,
                   sb.name as subject_name, c.room_no
            FROM attendance a
            JOIN students s ON a.student_id = s.id
            JOIN classes c ON a.class_id = c.id
            JOIN subjects sb ON c.subject_id = sb.id
            WHERE a.class_id = ? AND a.class_date = ?
            ORDER BY a.marked_time DESC
        """
        rows = conn.execute(query, (class_id, class_date)).fetchall()
        return [dict(r) for r in rows]


def get_attendance_stats(student_id: str) -> dict:
    """Compute overall + per-subject attendance stats for a student."""
    with get_db() as conn:
        # Total classes scheduled for student's dept/year
        student = conn.execute("SELECT * FROM students WHERE id=?", (student_id,)).fetchone()
        if not student:
            return {}

        total_classes = conn.execute(
            """SELECT COUNT(*) FROM classes c
               JOIN subjects s ON c.subject_id=s.id
               WHERE s.dept=? AND s.year=?""",
            (student["dept"], student["year"])
        ).fetchone()[0]

        attended = conn.execute(
            "SELECT COUNT(*) FROM attendance WHERE student_id=? AND status='present'",
            (student_id,)
        ).fetchone()[0]

        overall_pct = round((attended / total_classes * 100) if total_classes > 0 else 0, 1)

        # Per-subject breakdown
        subject_rows = conn.execute(
            """SELECT sb.name, sb.id as subject_id, sb.total_hours,
                      COUNT(a.id) as attended_count,
                      (SELECT COUNT(*) FROM classes c2
                       WHERE c2.subject_id=sb.id) as total_count
               FROM subjects sb
               LEFT JOIN classes c ON c.subject_id=sb.id
               LEFT JOIN attendance a ON a.class_id=c.id AND a.student_id=? AND a.status='present'
               WHERE sb.dept=? AND sb.year=?
               GROUP BY sb.id""",
            (student_id, student["dept"], student["year"])
        ).fetchall()

        subjects = []
        for r in subject_rows:
            pct = round((r["attended_count"] / r["total_count"] * 100)
                        if r["total_count"] > 0 else 0, 1)
            subjects.append({
                "subject": r["name"],
                "attended": r["attended_count"],
                "total": r["total_count"],
                "percentage": pct,
                "risk": "critical" if pct < 65 else "warning" if pct < 75 else "safe"
            })

        # Monthly breakdown (last 6 months)
        monthly = conn.execute(
            """SELECT strftime('%Y-%m', class_date) as month,
                      COUNT(*) as attended
               FROM attendance
               WHERE student_id=? AND status='present'
               GROUP BY month ORDER BY month DESC LIMIT 6""",
            (student_id,)
        ).fetchall()

        # Weekly (last 7 days)
        weekly = conn.execute(
            """SELECT class_date, COUNT(*) as attended
               FROM attendance
               WHERE student_id=? AND status='present'
                 AND class_date >= date('now','-7 days')
               GROUP BY class_date ORDER BY class_date""",
            (student_id,)
        ).fetchall()

        return {
            "overall_percentage": overall_pct,
            "total_classes": total_classes,
            "attended": attended,
            "absent": total_classes - attended,
            "subjects": subjects,
            "monthly": [dict(r) for r in monthly],
            "weekly": [dict(r) for r in weekly],
            "risk": "critical" if overall_pct < 65 else "warning" if overall_pct < 75 else "safe"
        }


# ─────────────────────── LEAVE REQUESTS ──────────────────────────────────────

def create_leave_request(student_id, req_type, from_date, to_date,
                          reason=None, event_name=None, venue=None) -> str:
    with get_db() as conn:
        req_id = "req-" + uuid.uuid4().hex[:8]
        conn.execute(
            """INSERT INTO leave_requests
               (id,student_id,req_type,from_date,to_date,reason,event_name,venue)
               VALUES (?,?,?,?,?,?,?,?)""",
            (req_id, student_id, req_type, from_date, to_date, reason, event_name, venue)
        )
        return req_id


def get_leave_requests(student_id: str) -> list:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM leave_requests WHERE student_id=? ORDER BY created_at DESC",
            (student_id,)
        ).fetchall()
        return [dict(r) for r in rows]


# ─────────────────────── NOTIFICATIONS ───────────────────────────────────────

def get_notifications(student_id: str) -> list:
    with get_db() as conn:
        rows = conn.execute(
            """SELECT * FROM notifications
               WHERE student_id=? OR student_id IS NULL
               ORDER BY created_at DESC LIMIT 50""",
            (student_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def mark_notifications_read(student_id: str):
    with get_db() as conn:
        conn.execute(
            "UPDATE notifications SET is_read=1 WHERE student_id=? OR student_id IS NULL",
            (student_id,)
        )


# ─────────────────────── REPORT QUERIES ──────────────────────────────────────

def get_daily_report_data(report_date: str, dept: str = None) -> dict:
    """All attendance records for a given date, grouped by class."""
    with get_db() as conn:
        query = """
            SELECT
                c.id as class_id, c.room_no, c.start_time, c.end_time,
                c.class_date, c.beacon_uuid,
                sb.name as subject_name, sb.code, sb.faculty, sb.dept,
                st.name as student_name, st.reg_no, st.section, st.year,
                a.id as att_id, a.marked_time, a.status,
                a.beacon_verified, a.face_verified,
                a.face_confidence, a.liveness_score
            FROM classes c
            JOIN subjects sb ON c.subject_id = sb.id
            LEFT JOIN attendance a ON a.class_id = c.id
            LEFT JOIN students st  ON a.student_id = st.id
            WHERE c.class_date = ?
        """
        params = [report_date]
        if dept:
            query += " AND sb.dept = ?"
            params.append(dept)
        query += " ORDER BY c.start_time, st.reg_no"
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_monthly_report_data(year_month: str, dept: str = None) -> list:
    """
    Per-student, per-subject attendance summary for a month.
    year_month: 'YYYY-MM'
    """
    with get_db() as conn:
        query = """
            SELECT
                st.reg_no, st.name as student_name, st.section, st.year, st.dept,
                sb.name as subject_name, sb.code, sb.faculty,
                COUNT(CASE WHEN a.status='present' THEN 1 END) as attended,
                COUNT(c.id) as total_classes,
                ROUND(COUNT(CASE WHEN a.status='present' THEN 1 END) * 100.0
                      / NULLIF(COUNT(c.id), 0), 1) as percentage
            FROM students st
            CROSS JOIN subjects sb
            LEFT JOIN classes c  ON c.subject_id=sb.id
                                 AND strftime('%Y-%m', c.class_date)=?
                                 AND sb.dept=st.dept AND sb.year=st.year
            LEFT JOIN attendance a ON a.class_id=c.id AND a.student_id=st.id
            WHERE 1=1
        """
        params = [year_month]
        if dept:
            query += " AND st.dept=?"
            params.append(dept)
        query += """
            GROUP BY st.id, sb.id
            HAVING total_classes > 0
            ORDER BY st.reg_no, sb.name
        """
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]