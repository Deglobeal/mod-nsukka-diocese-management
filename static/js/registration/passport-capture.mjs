export const CAPTURE_STABILITY_MS = 1500;

export function isGlassesDetected(result) {
    return Boolean(result && result.faceDetected === true && result.glasses === true);
}

export function canInitializeAutoCapture({
    livenessPassed,
    glassesCheckPassed,
    glassesDetected
}) {
    return livenessPassed === true && glassesCheckPassed === true &&
        glassesDetected === false;
}

export function initializeAutoCaptureCountdown(countdown, checks, now) {
    if (!canInitializeAutoCapture(checks)) return false;
    return countdown.start(now);
}

export function isCaptureEligible({
    faceCount,
    positioned,
    livenessPassed,
    facingForward,
    glassesCheckPassed,
    glassesDetected,
    lightingAdequate,
    stableForMs,
    captureInProgress
}) {
    return faceCount === 1 && positioned === true &&
        livenessPassed === true && facingForward === true &&
        glassesCheckPassed === true && lightingAdequate === true &&
        glassesDetected === false &&
        Number.isFinite(stableForMs) && stableForMs >= CAPTURE_STABILITY_MS &&
        captureInProgress !== true;
}

export class AutoCaptureCountdown {
    constructor(durationMs = 5000) {
        this.durationMs = durationMs;
        this.dueAt = null;
        this.fired = false;
    }

    start(now) {
        if (this.dueAt !== null || this.fired) return false;
        this.dueAt = now + this.durationMs;
        return true;
    }

    cancel() {
        this.dueAt = null;
        this.fired = false;
    }

    update(now) {
        if (this.dueAt === null) return { state: "idle" };
        if (this.fired) return { state: "fired" };
        const remainingMs = Math.max(0, this.dueAt - now);
        if (remainingMs === 0) {
            this.fired = true;
            return { state: "capture", seconds: 0 };
        }
        return {
            state: "countdown",
            seconds: Math.ceil(remainingMs / 1000)
        };
    }
}
