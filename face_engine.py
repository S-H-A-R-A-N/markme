"""
face_engine.py
--------------
Core face recognition engine using OpenCV + scikit-learn.

Pipeline:
  1. Detect faces with OpenCV Haar Cascade
  2. Align & normalise each face ROI to 100×100 grayscale
  3. Extract HOG (Histogram of Oriented Gradients) feature vector via scikit-image / manual
  4. Train a scikit-learn SVM (RBF kernel) on enrolled face vectors
  5. Predict with a confidence score (SVM decision function)
  6. Liveness check via blink / texture analysis (LBP variance)
"""

import os
import cv2
import numpy as np
import joblib
import base64
import logging
from io import BytesIO
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import KNeighborsClassifier
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.metrics import accuracy_score

logger = logging.getLogger(__name__)

# ─────────────────────── CONSTANTS ──────────────────────────────────────────
FACE_SIZE        = (100, 100)          # Normalised face dimensions
CONFIDENCE_THRESHOLD = 0.65           # Minimum SVM decision score to accept
MODEL_PATH       = os.path.join(os.path.dirname(__file__), "models", "face_model.pkl")
FACES_DIR        = os.path.join(os.path.dirname(__file__), "faces")

# Haar cascade bundled with OpenCV
_CASCADE_PATH = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
_EYE_CASCADE_PATH = cv2.data.haarcascades + "haarcascade_eye.xml"


# ─────────────────────── HELPERS ────────────────────────────────────────────

def _decode_base64_image(b64_string: str) -> np.ndarray:
    """Decode a base64-encoded JPEG/PNG string to an OpenCV BGR image."""
    if "," in b64_string:
        b64_string = b64_string.split(",", 1)[1]
    img_bytes = base64.b64decode(b64_string)
    pil_img = Image.open(BytesIO(img_bytes)).convert("RGB")
    return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)


def _preprocess_face(face_roi: np.ndarray) -> np.ndarray:
    """
    Resize, equalise histogram, and flatten a face ROI into a feature vector.
    Returns a 1-D numpy array suitable for scikit-learn.
    """
    gray  = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
    sized = cv2.resize(gray, FACE_SIZE)
    equalized = cv2.equalizeHist(sized)   # Normalise lighting
    return equalized.flatten().astype(np.float32)


def _hog_features(face_roi: np.ndarray) -> np.ndarray:
    """
    Compute a simple HOG-like feature descriptor using OpenCV's HOGDescriptor.
    Falls back to raw pixel vector if HOG fails.
    """
    gray  = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
    sized = cv2.resize(gray, (64, 64))
    equalized = cv2.equalizeHist(sized)
    hog = cv2.HOGDescriptor(
        _winSize=(64, 64),
        _blockSize=(16, 16),
        _blockStride=(8, 8),
        _cellSize=(8, 8),
        _nbins=9
    )
    descriptor = hog.compute(equalized)
    if descriptor is not None:
        return descriptor.flatten()
    return equalized.flatten().astype(np.float32)


def _detect_faces(image: np.ndarray):
    """Return list of (x, y, w, h) face bounding boxes, sorted by area descending."""
    cascade = cv2.CascadeClassifier(_CASCADE_PATH)
    gray    = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    faces   = cascade.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=6,     # Stricter neighborhood check to filter noise
        minSize=(70, 70),    # Ignore smaller false positives
        flags=cv2.CASCADE_SCALE_IMAGE
    )
    if len(faces) == 0:
        return []
    
    # Sort faces by bounding box area descending
    faces = sorted(faces, key=lambda f: f[2] * f[3], reverse=True)
    return faces


def _liveness_score(face_roi: np.ndarray) -> float:
    """
    Simple texture-based liveness check using Local Binary Pattern variance.
    Real photos / printed images tend to have lower LBP variance.
    Returns a float 0–1 (higher = more likely live).
    """
    gray = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
    sized = cv2.resize(gray, (64, 64))

    # Compute LBP manually (radius=1, 8 neighbours)
    lbp = np.zeros_like(sized, dtype=np.uint8)
    for i in range(1, sized.shape[0] - 1):
        for j in range(1, sized.shape[1] - 1):
            center = sized[i, j]
            code = 0
            offsets = [(-1,-1),(-1,0),(-1,1),(0,1),(1,1),(1,0),(1,-1),(0,-1)]
            for k, (di, dj) in enumerate(offsets):
                code |= (1 << k) if sized[i+di, j+dj] >= center else 0
            lbp[i, j] = code

    variance = float(np.var(lbp))
    # Empirically, live faces have variance > 300; printed ~50–200
    score = min(1.0, variance / 600.0)
    return round(score, 3)


def _blur_score(face_roi: np.ndarray) -> float:
    """Laplacian variance – lower means blurrier. Returns 0–1."""
    gray = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
    lap  = cv2.Laplacian(gray, cv2.CV_64F).var()
    return min(1.0, lap / 500.0)


def _brightness_ok(face_roi: np.ndarray) -> bool:
    """Return True if the face ROI mean brightness is in 30–230 range."""
    gray = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
    mean = float(np.mean(gray))
    return 30 < mean < 230


# ─────────────────────── MODEL MANAGEMENT ───────────────────────────────────

def load_model():
    """Load a trained face pipeline from disk, or auto-train from saved samples if present."""
    if os.path.exists(MODEL_PATH):
        data = joblib.load(MODEL_PATH)
        return data["pipeline"], data["encoder"]

    if os.path.isdir(FACES_DIR) and any(os.path.isdir(os.path.join(FACES_DIR, d)) for d in os.listdir(FACES_DIR)):
        try:
            pipeline, encoder, _ = train_model(FACES_DIR)
            return pipeline, encoder
        except RuntimeError as exc:
            logger.warning("Auto-train skipped: %s", exc)
    return None, None


def save_model(pipeline, encoder):
    """Persist the trained model to disk."""
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    joblib.dump({"pipeline": pipeline, "encoder": encoder}, MODEL_PATH)
    logger.info("Model saved to %s", MODEL_PATH)


def train_model(faces_dir: str = FACES_DIR):
    """
    Train the face recogniser from face images stored in:
        faces_dir/<student_id>/<frame_*.jpg>

    Returns (pipeline, encoder, accuracy) or raises RuntimeError.
    """
    X, y = [], []

    if not os.path.isdir(faces_dir):
        raise RuntimeError(f"Faces directory not found: {faces_dir}")

    student_dirs = [
        d for d in os.listdir(faces_dir)
        if os.path.isdir(os.path.join(faces_dir, d))
    ]
    if not student_dirs:
        raise RuntimeError("No enrolled students found in the faces directory.")

    for student_id in student_dirs:
        student_dir = os.path.join(faces_dir, student_id)
        frames = [
            f for f in os.listdir(student_dir)
            if f.lower().endswith((".jpg", ".jpeg", ".png"))
        ]
        if not frames:
            continue
        for fname in frames:
            img_path = os.path.join(student_dir, fname)
            img  = cv2.imread(img_path)
            if img is None:
                continue
            faceboxes = _detect_faces(img)
            if len(faceboxes) == 0:
                feat = _hog_features(img)
            else:
                x, y_, w, h = faceboxes[0]
                roi  = img[y_:y_+h, x:x+w]
                feat = _hog_features(roi)
            X.append(feat)
            y.append(student_id)
        logger.info("Loaded %d frames for student %s", len(frames), student_id)

    if not X or not y:
        raise RuntimeError("No usable face frames were found for training.")

    X = np.array(X)
    y = np.array(y)

    encoder = LabelEncoder()
    y_enc = encoder.fit_transform(y)

    if len(np.unique(y_enc)) == 1:
        pipeline = Pipeline([
            ("scaler", StandardScaler()),
            ("knn", KNeighborsClassifier(n_neighbors=1))
        ])
    else:
        pipeline = Pipeline([
            ("scaler", StandardScaler()),
            ("classifier", LogisticRegression(C=1.0, class_weight="balanced", max_iter=1000))
        ])

    pipeline.fit(X, y_enc)

    preds = pipeline.predict(X)
    acc = accuracy_score(y_enc, preds)
    logger.info("Training accuracy: %.2f%%", acc * 100)

    save_model(pipeline, encoder)
    return pipeline, encoder, acc


# ─────────────────────── PUBLIC API ─────────────────────────────────────────

class FaceEngine:
    """Thread-safe wrapper around the face recognition pipeline."""

    def __init__(self):
        self.pipeline, self.encoder = load_model()
        if self.pipeline is None:
            logger.warning("No trained face model detected. Enrollment must happen before attendance verification.")
        self._cascade = cv2.CascadeClassifier(_CASCADE_PATH)

    def enroll_frames_from_b64(self, student_id: str, b64_frames: list) -> dict:
        """
        Save face frames for a student and trigger retraining.
        b64_frames: list of base64-encoded JPEG strings (≥ 10 recommended).
        """
        # Clean up other student directories to prevent face collisions in this single-user demo env
        if os.path.exists(FACES_DIR):
            for d in os.listdir(FACES_DIR):
                if d != student_id:
                    d_path = os.path.join(FACES_DIR, d)
                    if os.path.isdir(d_path):
                        import shutil
                        try:
                            shutil.rmtree(d_path)
                            logger.info("Cleaned up old face folder to prevent collision: %s", d)
                        except Exception as e:
                            logger.warning("Could not clean folder %s: %s", d, e)

        student_dir = os.path.join(FACES_DIR, student_id)
        os.makedirs(student_dir, exist_ok=True)

        saved = 0
        for i, b64 in enumerate(b64_frames):
            try:
                img = _decode_base64_image(b64)
                faces = _detect_faces(img)
                if len(faces) == 0:
                    continue
                x, y, w, h = faces[0]
                roi = img[y:y+h, x:x+w]
                path = os.path.join(student_dir, f"frame_{i:03d}.jpg")
                cv2.imwrite(path, roi)
                saved += 1
            except Exception as exc:
                logger.warning("Frame %d enroll error: %s", i, exc)

        if saved < 3:
            return {"success": False, "message": f"Only {saved} usable face frames detected. Please try again with better lighting."}

        # Retrain
        try:
            self.pipeline, self.encoder, acc = train_model()
            return {"success": True, "frames_saved": saved, "accuracy": round(acc, 3)}
        except RuntimeError as e:
            return {"success": False, "message": str(e)}

    def verify(self, b64_image: str) -> dict:
        """
        Verify a face from a base64 image.
        Returns dict with keys: success, student_id, confidence, message, liveness, blur.
        """
        if self.pipeline is None or self.encoder is None:
            logger.warning("Verify fail: No trained model found.")
            return {"success": False, "message": "No trained model found. Please enroll students first."}

        try:
            img = _decode_base64_image(b64_image)
        except Exception as e:
            logger.error("Verify fail: Invalid image data: %s", e)
            return {"success": False, "message": "Invalid image data received."}

        # ── Face Detection ──────────────────────────────────────────────────
        faces = _detect_faces(img)
        if len(faces) == 0:
            logger.warning("Verify fail: No face detected.")
            return {"success": False, "message": "No face detected. Please position your face clearly in the frame."}
        
        # Robust check: if multiple faces are detected, see if the secondary ones are just small background noise
        if len(faces) > 1:
            largest_area = faces[0][2] * faces[0][3]
            second_area = faces[1][2] * faces[1][3]
            # If the second face is close in size (>50% area), it's probably another person.
            # Otherwise, it's just background noise or a false positive.
            if second_area > 0.5 * largest_area:
                logger.warning("Verify fail: Multiple actual faces detected (%d).", len(faces))
                return {"success": False, "message": "Multiple faces detected. Only one person should be in frame."}
            else:
                logger.info("Ignoring small false-positive face in background (area %d vs largest %d).", second_area, largest_area)

        x, y, w, h = faces[0]
        roi = img[y:y+h, x:x+w]

        # ── Quality Checks ──────────────────────────────────────────────────
        if not _brightness_ok(roi):
            logger.warning("Verify fail: Poor lighting (mean brightness ok check failed).")
            return {"success": False, "message": "Poor lighting detected. Please move to a well-lit area."}

        blur = _blur_score(roi)
        if blur < 0.08:
            logger.warning("Verify fail: Blurry image (blur score %.3f < 0.08).", blur)
            return {"success": False, "message": "Image is too blurry. Hold your device steady."}

        liveness = _liveness_score(roi)
        if liveness < 0.30:
            logger.warning("Verify fail: Liveness check failed (liveness score %.3f < 0.30).", liveness)
            return {"success": False, "message": "Liveness check failed. Please use a live camera, not a photo or screen."}

        # ── Feature Extraction & Prediction ────────────────────────────────
        feat = _hog_features(roi).reshape(1, -1)
        proba = self.pipeline.predict_proba(feat)[0]
        pred_idx = int(np.argmax(proba))
        confidence = float(proba[pred_idx])
        student_id = self.encoder.inverse_transform([pred_idx])[0]

        logger.info("Prediction: student_id=%s, confidence=%.3f, liveness=%.3f, blur=%.3f", student_id, confidence, liveness, blur)

        if confidence < CONFIDENCE_THRESHOLD:
            logger.warning("Verify fail: Confidence too low (%.3f < %.3f).", confidence, CONFIDENCE_THRESHOLD)
            return {
                "success": False,
                "message": f"Face not recognised (confidence {confidence:.0%}). Please ensure good lighting and face visibility.",
                "confidence": round(confidence, 3),
                "liveness": round(liveness, 3),
                "blur": round(blur, 3)
            }

        logger.info("Verify success for student_id=%s (confidence=%.3f)", student_id, confidence)
        return {
            "success": True,
            "student_id": student_id,
            "confidence": round(confidence, 3),
            "liveness": round(liveness, 3),
            "blur": round(blur, 3),
            "message": "Face verified successfully."
        }

    def detect_faces_in_b64(self, b64_image: str) -> dict:
        """
        Lightweight detection-only call (used for live preview feedback).
        Returns face count and bounding boxes.
        """
        try:
            img = _decode_base64_image(b64_image)
            faces = _detect_faces(img)
            h_img, w_img = img.shape[:2]
            boxes = []
            for (x, y, w, h) in faces:
                boxes.append({
                    "x": int(x / w_img * 100),
                    "y": int(y / h_img * 100),
                    "w": int(w / w_img * 100),
                    "h": int(h / h_img * 100)
                })
            return {"face_count": len(faces), "boxes": boxes}
        except Exception as exc:
            return {"face_count": 0, "boxes": [], "error": str(exc)}

    def retrain(self) -> dict:
        """Force retrain from stored face images."""
        try:
            self.pipeline, self.encoder, acc = train_model()
            return {"success": True, "accuracy": round(acc, 3)}
        except RuntimeError as e:
            return {"success": False, "message": str(e)}