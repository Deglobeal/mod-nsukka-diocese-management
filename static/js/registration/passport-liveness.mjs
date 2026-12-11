const OPEN_EAR = 0.24;
const CLOSED_EAR = 0.19;
export const FORWARD_YAW_TOLERANCE = 0.035;

export function isForwardFacing(yaw, baselineYaw) {
    return Number.isFinite(yaw) && Number.isFinite(baselineYaw) &&
        Math.abs(yaw - baselineYaw) <= FORWARD_YAW_TOLERANCE;
}

export function eyeAspectRatio(landmarks, points) {
    if (!landmarks || points.some((index) => !landmarks[index])) return null;
    const distance = (a, b) => Math.hypot(
        landmarks[a].x - landmarks[b].x,
        landmarks[a].y - landmarks[b].y
    );
    const horizontal = distance(points[0], points[3]);
    if (!horizontal) return null;
    return (distance(points[1], points[5]) + distance(points[2], points[4])) /
        (2 * horizontal);
}

export function getFaceMeasurements(landmarks) {
    if (!landmarks || landmarks.length < 264) return null;
    const leftEye = eyeAspectRatio(landmarks, [33, 160, 158, 133, 153, 144]);
    const rightEye = eyeAspectRatio(landmarks, [362, 385, 387, 263, 373, 380]);
    const nose = landmarks[1];
    const eyeMidpoint = (landmarks[33].x + landmarks[263].x) / 2;
    const eyeWidth = Math.abs(landmarks[33].x - landmarks[263].x);
    let eyeDeltaX = landmarks[263].x - landmarks[33].x;
    let eyeDeltaY = landmarks[263].y - landmarks[33].y;
    if (eyeDeltaX < 0) {
        eyeDeltaX *= -1;
        eyeDeltaY *= -1;
    }
    const xs = landmarks.map((point) => point.x);
    const ys = landmarks.map((point) => point.y);
    return {
        eyeAspect: leftEye === null || rightEye === null
            ? null
            : (leftEye + rightEye) / 2,
        yaw: eyeWidth ? (nose.x - eyeMidpoint) / eyeWidth : null,
        roll: eyeWidth ? Math.atan2(eyeDeltaY, eyeDeltaX) : null,
        bounds: {
            left: Math.min(...xs), right: Math.max(...xs),
            top: Math.min(...ys), bottom: Math.max(...ys)
        }
    };
}

export class LivenessSession {
    constructor({ timeoutMs = 30000, minimumBlinkMs = 80 } = {}) {
        this.startedAt = null;
        this.timeoutMs = timeoutMs;
        this.minimumBlinkMs = minimumBlinkMs;
        this.sawOpenEyes = false;
        this.closedAt = null;
        this.state = "waiting";
    }

    get complete() {
        return this.state === "complete";
    }

    resetBlink() {
        this.sawOpenEyes = false;
        this.closedAt = null;
    }

    step({ faceCount, eyeAspect }, now) {
        if (this.complete) return { state: "complete" };
        if (this.startedAt !== null && now - this.startedAt > this.timeoutMs) {
            this.state = "timeout";
            return { state: this.state };
        }
        if (faceCount !== 1) {
            this.resetBlink();
            return { state: faceCount > 1 ? "multiple-faces" : "no-face" };
        }
        if (this.state === "waiting") {
            this.state = "challenge";
            this.startedAt = now;
            return { state: "challenge", challenge: "blink" };
        }

        if (Number.isFinite(eyeAspect)) {
            if (!this.sawOpenEyes && eyeAspect >= OPEN_EAR) {
                this.sawOpenEyes = true;
            } else if (this.sawOpenEyes && this.closedAt === null && eyeAspect <= CLOSED_EAR) {
                this.closedAt = now;
            }
            if (
                this.closedAt !== null && eyeAspect >= OPEN_EAR &&
                now - this.closedAt >= this.minimumBlinkMs
            ) {
                this.state = "complete";
            }
        }
        return this.complete
            ? { state: "complete" }
            : { state: "challenge", challenge: "blink" };
    }
}
