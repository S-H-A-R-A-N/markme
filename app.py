"""
app.py
------
Flask REST API for MarkMe Student Portal.
Run:  python app.py
"""

import os
import logging
import uuid
from datetime import datetime, date
from flask import Flask, request, jsonify, send_file, after_this_request
from flask_cors import CORS
import io

# Local modules
import database as db
from face_engine import FaceEngine
from reports import generate_daily_report, generate_monthly_report

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app, origins="*")

# Initialise DB on startup
db.init_db()

# Initialise face engine (loads model if available)
face_engine = FaceEngine()

# ─────────────────────── HEALTH ──────────────────────────────────────────────

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "model_loaded": face_engine.pipeline is not None,
        "timestamp": datetime.now().isoformat()
    })


# ─────────────────────── AUTH / STUDENT ──────────────────────────────────────

@app.route("/api/student/register", methods=["POST"])
def register_student():
    data = request.get_json(force=True)
    required = ["name", "reg_no", "dept", "year", "email"]
    for field in required:
        if not data.get(field):
            return jsonify({"success": False, "message": f"'{field}' is required."}), 400

    try:
        student_id = db.upsert_student(
            name      = data["name"],
            reg_no    = data["reg_no"],
            dept      = data["dept"],
            year      = int(data["year"]),
            section   = data.get("section", "A"),
            email     = data["email"],
            google_id = data.get("google_id")
        )
        student = db.get_student(student_id)
        return jsonify({"success": True, "student": student})
    except Exception as e:
        logger.error("Register error: %s", e)
        return jsonify({"success": False, "message": str(e)}), 500


@app.route("/api/student/<student_id>", methods=["GET"])
def get_student(student_id):
    student = db.get_student(student_id)
    if not student:
        return jsonify({"success": False, "message": "Student not found."}), 404
    return jsonify({"success": True, "student": student})


@app.route("/api/student/by-reg/<reg_no>", methods=["GET"])
def get_student_by_reg(reg_no):
    student = db.get_student_by_reg(reg_no)
    if not student:
        return jsonify({"success": False, "message": "Student not found."}), 404
    return jsonify({"success": True, "student": student})


# ─────────────────────── FACE ENROLLMENT ─────────────────────────────────────

@app.route("/api/face/enroll", methods=["POST"])
def enroll_face():
    """
    Enroll student face from captured frames.
    Body: { student_id, frames: [base64, ...] }
    """
    data = request.get_json(force=True)
    student_id = data.get("student_id")
    frames     = data.get("frames", [])

    if not student_id:
        return jsonify({"success": False, "message": "student_id is required."}), 400
    if len(frames) < 5:
        return jsonify({"success": False, "message": "At least 5 frames are required."}), 400

    result = face_engine.enroll_frames_from_b64(student_id, frames)
    if result.get("success"):
        db.mark_face_enrolled(student_id)
    return jsonify(result)


@app.route("/api/face/detect", methods=["POST"])
def detect_face():
    """Live detection only — returns face count and bounding boxes."""
    data  = request.get_json(force=True)
    b64   = data.get("image")
    if not b64:
        return jsonify({"face_count": 0, "boxes": []}), 400
    result = face_engine.detect_faces_in_b64(b64)
    return jsonify(result)


@app.route("/api/face/verify", methods=["POST"])
def verify_face():
    """
    Verify face for attendance.
    Body: { image: base64, student_id: str }
    Returns: { success, student_id, confidence, liveness, message }
    """
    data       = request.get_json(force=True)
    b64        = data.get("image")
    claimed_id = data.get("student_id")

    if not b64:
        return jsonify({"success": False, "message": "No image provided."}), 400

    result = face_engine.verify(b64)

    # Extra check: verify returned student_id matches claimed
    if result.get("success") and claimed_id:
        if result.get("student_id") != claimed_id:
            return jsonify({
                "success": False,
                "message": "Face does not match the registered student.",
                "confidence": result.get("confidence", 0)
            })

    return jsonify(result)


@app.route("/api/face/retrain", methods=["POST"])
def retrain_model():
    result = face_engine.retrain()
    return jsonify(result)


# ─────────────────────── CLASSES / SCHEDULE ──────────────────────────────────

@app.route("/api/classes/today", methods=["GET"])
def classes_today():
    today = date.today().isoformat()
    dept  = request.args.get("dept")
    year  = request.args.get("year", type=int)
    student_id = request.args.get("student_id")
    classes = db.get_classes_for_date(today, dept, year, student_id)
    return jsonify({"success": True, "classes": classes, "date": today})


@app.route("/api/classes/date/<class_date>", methods=["GET"])
def classes_by_date(class_date):
    dept  = request.args.get("dept")
    year  = request.args.get("year", type=int)
    classes = db.get_classes_for_date(class_date, dept, year)
    return jsonify({"success": True, "classes": classes})


@app.route("/api/classes/beacon/<beacon_uuid>", methods=["GET"])
def class_by_beacon(beacon_uuid):
    today = date.today().isoformat()
    cls   = db.get_class_by_beacon(beacon_uuid, today)
    if not cls:
        return jsonify({"success": False, "message": "No class found for this beacon today."}), 404
    return jsonify({"success": True, "class": cls})


@app.route("/api/subjects", methods=["GET"])
def get_subjects():
    dept = request.args.get("dept")
    subjects = db.get_all_subjects(dept)
    return jsonify({"success": True, "subjects": subjects})


# ─────────────────────── ATTENDANCE ──────────────────────────────────────────

@app.route("/api/attendance/mark", methods=["POST"])
def mark_attendance():
    """
    Mark attendance after Bluetooth + Face verification.
    Body: {
      student_id, class_id, beacon_uuid, face_confidence,
      liveness_score, rssi, device_info
    }
    """
    data = request.get_json(force=True)
    required = ["student_id", "class_id", "beacon_uuid", "face_confidence"]
    for f in required:
        if data.get(f) is None:
            return jsonify({"success": False, "message": f"'{f}' is required."}), 400

    # Server-side validation
    if not data.get("beacon_uuid"):
        return jsonify({"success": False, "message": "Beacon not verified."}), 400
    if float(data.get("face_confidence", 0)) < 0.65:
        return jsonify({"success": False, "message": "Face confidence too low."}), 400

    try:
        record = db.mark_attendance(
            student_id      = data["student_id"],
            class_id        = data["class_id"],
            class_date      = date.today().isoformat(),
            beacon_uuid     = data["beacon_uuid"],
            face_confidence = float(data["face_confidence"]),
            liveness_score  = float(data.get("liveness_score", 0)),
            rssi            = int(data.get("rssi", 0)),
            device_info     = data.get("device_info")
        )
        return jsonify({"success": True, "attendance": record})
    except ValueError as e:
        return jsonify({"success": False, "message": str(e)}), 409
    except Exception as e:
        logger.error("Mark attendance error: %s", e)
        return jsonify({"success": False, "message": "Server error. Please try again."}), 500


@app.route("/api/attendance/<student_id>", methods=["GET"])
def get_attendance(student_id):
    month = request.args.get("month")  # YYYY-MM
    records = db.get_attendance_for_student(student_id, month)
    return jsonify({"success": True, "records": records})


@app.route("/api/attendance/<student_id>/stats", methods=["GET"])
def get_stats(student_id):
    stats = db.get_attendance_stats(student_id)
    return jsonify({"success": True, "stats": stats})


@app.route("/api/attendance/class/<class_id>", methods=["GET"])
def get_attendance_for_class(class_id):
    """Retrieve attendance records for a specific class on a given date."""
    class_date = request.args.get("date")
    if not class_date:
        class_date = date.today().isoformat()
    records = db.get_attendance_for_class(class_id, class_date)
    return jsonify({"success": True, "records": records})


# ─────────────────────── LEAVE REQUESTS ──────────────────────────────────────

@app.route("/api/leave", methods=["POST"])
def create_leave():
    data = request.get_json(force=True)
    required = ["student_id", "req_type", "from_date", "to_date"]
    for f in required:
        if not data.get(f):
            return jsonify({"success": False, "message": f"'{f}' is required."}), 400
    try:
        req_id = db.create_leave_request(
            student_id = data["student_id"],
            req_type   = data["req_type"],
            from_date  = data["from_date"],
            to_date    = data["to_date"],
            reason     = data.get("reason"),
            event_name = data.get("event_name"),
            venue      = data.get("venue")
        )
        return jsonify({"success": True, "request_id": req_id})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route("/api/leave/<student_id>", methods=["GET"])
def get_leave(student_id):
    records = db.get_leave_requests(student_id)
    return jsonify({"success": True, "requests": records})


# ─────────────────────── NOTIFICATIONS ───────────────────────────────────────

@app.route("/api/notifications/<student_id>", methods=["GET"])
def get_notifications(student_id):
    notifs = db.get_notifications(student_id)
    return jsonify({"success": True, "notifications": notifs})


@app.route("/api/notifications/<student_id>/read", methods=["POST"])
def mark_read(student_id):
    db.mark_notifications_read(student_id)
    return jsonify({"success": True})


# ─────────────────────── REPORTS ─────────────────────────────────────────────

@app.route("/api/reports/daily", methods=["GET"])
def daily_report():
    """
    Query params: date (YYYY-MM-DD), dept (optional)
    Returns: Excel file download
    """
    report_date = request.args.get("date", date.today().isoformat())
    dept        = request.args.get("dept")

    try:
        rows     = db.get_daily_report_data(report_date, dept)
        xlsx_bytes = generate_daily_report(rows, report_date)
        filename = f"MarkMe_Daily_Attendance_{report_date}.xlsx"

        return send_file(
            io.BytesIO(xlsx_bytes),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        logger.error("Daily report error: %s", e)
        return jsonify({"success": False, "message": str(e)}), 500


@app.route("/api/reports/monthly", methods=["GET"])
def monthly_report():
    """
    Query params: month (YYYY-MM), dept (optional)
    Returns: Excel file download
    """
    year_month = request.args.get("month", date.today().strftime("%Y-%m"))
    dept       = request.args.get("dept")

    try:
        rows       = db.get_monthly_report_data(year_month, dept)
        xlsx_bytes = generate_monthly_report(rows, year_month)
        filename   = f"MarkMe_Monthly_Attendance_{year_month}.xlsx"

        return send_file(
            io.BytesIO(xlsx_bytes),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        logger.error("Monthly report error: %s", e)
        return jsonify({"success": False, "message": str(e)}), 500


# ─────────────────────── BLUETOOTH BEACON VALIDATE ───────────────────────────

@app.route("/api/beacon/validate", methods=["POST"])
def validate_beacon():
    """
    Server-side beacon validation.
    Body: { beacon_uuid, rssi, student_id }
    """
    data       = request.get_json(force=True)
    beacon_uuid = data.get("beacon_uuid", "").upper()
    rssi        = int(data.get("rssi", -999))
    student_id  = data.get("student_id")

    today = date.today().isoformat()
    cls   = db.get_class_by_beacon(beacon_uuid, today)

    if not cls:
        return jsonify({
            "success": False,
            "message": "No class found for this beacon. You may be in the wrong room."
        })

    threshold = cls.get("rssi_threshold", -70)
    if rssi < threshold:
        return jsonify({
            "success": False,
            "message": f"Signal too weak (RSSI {rssi} dBm). Move closer to the classroom beacon."
        })

    return jsonify({
        "success":     True,
        "class":       cls,
        "rssi":        rssi,
        "message":     f"Beacon verified — {cls['subject_name']} in {cls['room_no']}"
    })


# ─────────────────────── ENTRY POINT ─────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    logger.info("MarkMe backend starting on http://127.0.0.1:%d", port)
    app.run(host="0.0.0.0", port=port, debug=True)