"""
train_model.py
--------------
Standalone CLI script to train / retrain the face recognition model.

Usage:
    python train_model.py                    # train from faces/ directory
    python train_model.py --faces ./faces    # custom faces directory
    python train_model.py --add-student      # interactive: capture frames from webcam
"""

import os
import sys
import cv2
import argparse
import logging
import time

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# Ensure the backend package is importable
sys.path.insert(0, os.path.dirname(__file__))
from face_engine import train_model, FACES_DIR, _detect_faces


def capture_student_faces(student_id: str, faces_dir: str, num_frames: int = 50):
    """
    Open the webcam and capture `num_frames` face frames for a student.
    Press 'q' to stop early.
    """
    student_dir = os.path.join(faces_dir, student_id)
    os.makedirs(student_dir, exist_ok=True)

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        logger.error("Cannot open webcam.")
        return 0

    saved = 0
    logger.info("Capturing faces for student '%s'. Press 'q' to stop.", student_id)
    logger.info("Look at the camera and move your head slightly for variety.")

    while saved < num_frames:
        ret, frame = cap.read()
        if not ret:
            break

        faces = _detect_faces(frame)
        display = frame.copy()

        for (x, y, w, h) in faces:
            cv2.rectangle(display, (x, y), (x+w, y+h), (0, 255, 0), 2)
            roi = frame[y:y+h, x:x+w]
            path = os.path.join(student_dir, f"frame_{saved:03d}.jpg")
            cv2.imwrite(path, roi)
            saved += 1
            cv2.putText(display, f"Captured: {saved}/{num_frames}",
                        (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)

        cv2.putText(display, f"Student: {student_id} | Frames: {saved}/{num_frames}",
                    (10, display.shape[0]-10), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (255, 255, 255), 1)
        cv2.imshow("MarkMe — Face Enrollment", display)

        # Small delay to get variety
        time.sleep(0.1)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()
    logger.info("Saved %d face frames for %s", saved, student_id)
    return saved


def main():
    parser = argparse.ArgumentParser(
        description="MarkMe Face Recognition Model Trainer"
    )
    parser.add_argument("--faces", default=FACES_DIR,
                        help="Path to faces directory (default: ./faces)")
    parser.add_argument("--add-student", action="store_true",
                        help="Capture faces for a new student via webcam")
    parser.add_argument("--student-id", default=None,
                        help="Student ID (reg number) for webcam capture")
    parser.add_argument("--frames", type=int, default=50,
                        help="Number of frames to capture per student (default: 50)")
    args = parser.parse_args()

    if args.add_student:
        student_id = args.student_id or input("Enter Student Register Number: ").strip()
        if not student_id:
            logger.error("Student ID is required.")
            sys.exit(1)
        saved = capture_student_faces(student_id, args.faces, args.frames)
        if saved < 3:
            logger.error("Not enough frames captured. Please try again.")
            sys.exit(1)
        logger.info("Proceeding to retrain model...")

    logger.info("Training model from: %s", args.faces)
    try:
        pipeline, encoder, acc = train_model(args.faces)
        logger.info("=" * 50)
        logger.info("Training complete!")
        logger.info("  Students enrolled : %d", len(encoder.classes_))
        logger.info("  Student IDs       : %s", list(encoder.classes_))
        logger.info("  Training accuracy : %.2f%%", acc * 100)
        logger.info("  Model saved to    : models/face_model.pkl")
        logger.info("=" * 50)
    except RuntimeError as e:
        logger.error("Training failed: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()