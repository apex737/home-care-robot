"""Input: BGR8, registered depth in metres, RGB calibration and seconds."""
from dataclasses import dataclass
import cv2 as cv
import numpy as np

IDS = (0, 1, 2)
SQUARE = .05 * np.array([[-1., 1, 0], [1., 1, 0], [1., -1, 0], [-1., -1, 0]])
DICT = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)


@dataclass
class Frame:
    bgr: np.ndarray
    depth: np.ndarray
    K: np.ndarray
    dist: np.ndarray
    time: float


def invert(r, t):
    R = cv.Rodrigues(r)[0]
    C = -R.T @ t.reshape(3)
    forward = R.T[:, 2]
    yaw = np.degrees(np.arctan2(forward[0], -forward[2]))
    return C, yaw


def median_depth(depth, corners):
    mask = np.zeros(depth.shape, np.uint8)
    center = corners.mean(axis=0)
    poly = np.rint(center + .75 * (corners - center)).astype(np.int32)
    cv.fillConvexPoly(mask, poly, 1)
    z = depth[mask > 0]
    valid = z[np.isfinite(z) & (z > 0)]
    if len(valid) < max(20, .5 * len(z)):
        return None
    return float(np.median(valid))


def estimate(frame, corners):
    p = np.ascontiguousarray(corners, dtype=float).reshape(4, 2)
    if abs(cv.contourArea(p.astype('float32'))) < 400:
        return None, 'too small'
    # A fixed virtual camera tilt avoids the IPPE Rodrigues singularity
    # near 180 degrees for upright tags. Undo it before scoring in pixels.
    tilt = cv.Rodrigues(np.array([.3, 0., 0.]))[0]
    rays = cv.undistortPoints(p, frame.K, frame.dist, R=tilt)
    _, rv, tv, *_ = cv.solvePnPGeneric(
        SQUARE, rays, np.eye(3), None, flags=cv.SOLVEPNP_IPPE_SQUARE)
    candidates = []
    for r, t in zip(rv, tv):
        if not (np.isfinite(r).all() and np.isfinite(t).all()):
            continue
        R = tilt.T @ cv.Rodrigues(r)[0]
        t = tilt.T @ t
        r = cv.Rodrigues(R)[0]
        C, yaw = invert(r, t)
        if C[2] <= 0 or t[2, 0] <= .071 or abs(yaw) >= 85:
            continue
        projected = cv.projectPoints(SQUARE, r, t, frame.K, frame.dist)[0]
        rms = np.sqrt(np.mean(np.sum((projected.reshape(4, 2) - p)**2, axis=1)))
        candidates.append((rms, r, t, C, yaw))
    candidates.sort(key=lambda item: item[0])
    if not candidates or candidates[0][0] > 2:
        return None, 'bad PnP'
    rms, r, t, C, yaw = candidates[0]
    if len(candidates) > 1:
        err, other, *_ = candidates[1]
        delta = cv.Rodrigues(r)[0].T @ cv.Rodrigues(other)[0]
        angle = np.degrees(np.arccos(np.clip((np.trace(delta)-1)/2, -1, 1)))
        if err - rms < .25 and angle > 6:
            return None, 'ambiguous'
    z = median_depth(frame.depth, p)
    if z is None:
        return None, 'no depth'
    x, _, tz = t.ravel()
    bearing = np.degrees(np.arctan2(x, tz))
    raw = np.array([*C, tz, z, bearing, yaw])
    reason = 'Z mismatch' if abs(tz-z) > max(.04, .08*tz) else ''
    return (r, t, raw), reason


class Tracker:
    def __init__(self):
        params = cv.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv.aruco.CORNER_REFINE_SUBPIX
        self.detector = cv.aruco.ArucoDetector(DICT, params)
        self.history = {}

    def update(self, frame):
        corners, ids, _ = self.detector.detectMarkers(frame.bgr)
        found = {}
        if ids is not None:
            for i, c in zip(ids.flatten(), corners):
                if i in IDS:
                    found[i] = None if i in found else c.reshape(4, 2)
        results = {}
        for i in IDS:
            p = found.get(i)
            pose, reason = None, 'duplicate' if i in found else 'lost'
            if p is not None:
                try:
                    pose, reason = estimate(frame, p)
                except cv.error:
                    reason = 'PnP failed'
            filtered = None
            prev = self.history.pop(i, None)
            if not reason:
                raw = pose[2]
                if prev and 0 < frame.time - prev[0] < .2:
                    diff = raw - prev[1]
                    if abs(diff[6]) > 12 or np.linalg.norm(diff[:3]) > .12:
                        reason = 'jump'
                    else:
                        filtered = .35*raw + .65*prev[2]
                else:
                    filtered = raw.copy()
                if not reason:
                    self.history[i] = frame.time, raw, filtered
            results[i] = p, pose, filtered, reason
        return results
