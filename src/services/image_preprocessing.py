import cv2
import numpy as np
from PIL import Image, ImageOps


def load_bgr(image: Image.Image) -> np.ndarray:
    """Apply EXIF orientation and flatten transparency onto white before BGR
    conversion.
    """
    image = ImageOps.exif_transpose(image)
    if image.has_transparency_data:
        background = Image.new("RGBA", image.size, "white")
        image = Image.alpha_composite(background, image.convert("RGBA"))
    return cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)


def _skew_angle(gray: np.ndarray) -> float:
    # Estimate text row alignment on a small copy, keeping OCR at full resolution.
    """Estimate the rotation that aligns text rows, returning zero for weak evidence."""
    scale = min(1.0, 1000 / max(gray.shape))
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    count = cv2.countNonZero(ink)
    if count < 100 or count > ink.size * 0.35:
        return 0.0
    y, x = np.nonzero(ink)
    x = x.astype(float) - gray.shape[1] / 2

    def score(angle: float) -> float:
        # Aligned rows concentrate more foreground pixels on the same scanlines.
        """Score a candidate angle by how tightly ink pixels cluster into horizontal
        rows.
        """
        rows = np.rint(y - x * np.tan(np.radians(angle))).astype(int)
        histogram = np.bincount(rows - rows.min()).astype(float)
        return float(histogram @ histogram)

    coarse = max(range(-12, 13), key=score)
    angle = max((coarse + i / 4 for i in range(-3, 4)), key=score)
    if abs(angle) < 0.5 or score(angle) < 1.1 * score(0):
        return 0.0
    return angle


def prepare_for_ocr(bgr: np.ndarray) -> np.ndarray:
    """Stretch contrast and correct skew on an expanded canvas before BGR conversion."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    # Limit contrast stretching to scans with a narrow intensity range.
    low, high = np.percentile(gray, [1, 99])
    if 8 <= high - low < 160:
        stretched = (gray.astype(np.float32) - low) * 255 / (high - low)
        gray = np.clip(stretched, 0, 255).astype(np.uint8)
    angle = _skew_angle(gray)
    if angle:
        height, width = gray.shape
        center = (width / 2, height / 2)
        matrix = cv2.getRotationMatrix2D(center, angle, 1)
        # Expand the canvas so corner labels and totals are preserved.
        size = np.ceil(np.abs(matrix[:, :2]) @ [width, height]).astype(int)
        matrix[:, 2] += size / 2 - center
        gray = cv2.warpAffine(gray, matrix, tuple(size), borderValue=255)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
