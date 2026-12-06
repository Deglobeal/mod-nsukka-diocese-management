(() => {
  const root = document.querySelector("#attendance-scanner");
  const form = document.querySelector("#attendance-lookup-form");
  const input = document.querySelector("#id_credential");
  if (!root || !form || !input) return;

  const endpoint = root.dataset.endpoint;
  const video = document.querySelector("#attendance-camera");
  const cameraButton = document.querySelector("#attendance-camera-start");
  const voiceButton = document.querySelector("#attendance-voice-start");
  const voiceConfirm = document.querySelector("#attendance-voice-confirm");
  const voiceReview = document.querySelector("#attendance-voice-review");
  const methodInput = document.querySelector("#attendance-method");
  const resultTitle = document.querySelector("#attendance-result-title");
  const resultMessage = document.querySelector("#attendance-result-message");
  const resultPerson = document.querySelector("#attendance-result-person");
  const specialForm = document.querySelector("#attendance-special-form");
  const cameraStatus = document.querySelector("#attendance-camera-status");
  let stream;
  let inFlight = false;
  let lastCode = "";
  let lastSeenAt = 0;
  let voiceRecognition;
  let voiceModId = "";

  const titleFor = (operation) => ({
    checked_in: "CHECK-IN SUCCESSFUL", checked_out: "CHECK-OUT SUCCESSFUL",
    already_checked_in: "ALREADY CHECKED IN", already_checked_out: "ALREADY CHECKED OUT",
    checkout_closed: "ALREADY CHECKED IN", checkin_closed: "CHECK-IN WINDOW CLOSED",
    review: "MEMBER REQUIRES REVIEW", membership_not_eligible: "MEMBERSHIP NOT ELIGIBLE", member_not_found: "MEMBER NOT FOUND",
    completed: "EVENT COMPLETED", error: "ATTENDANCE NOT RECORDED",
  }[operation] || operation.replaceAll("_", " ").toUpperCase());

  const playSuccess = () => {
    try {
      const context = new (window.AudioContext || window.webkitAudioContext)();
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.frequency.value = 880;
      gain.gain.setValueAtTime(0.08, context.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, context.currentTime + 0.16);
      oscillator.connect(gain).connect(context.destination);
      oscillator.start();
      oscillator.stop(context.currentTime + 0.16);
      oscillator.onended = () => context.close();
    } catch (_error) { /* Audio feedback is optional. */ }
  };

  const showResult = (data) => {
    resultTitle.textContent = titleFor(data.operation);
    resultMessage.textContent = data.message || "Attendance could not be recorded.";
    resultPerson.textContent = data.name ? `${data.name}${data.mod_id ? ` · ${data.mod_id}` : ""}` : "";
    resultTitle.dataset.state = ["checked_in", "checked_out"].includes(data.operation) ? "success" : "notice";
    if (["checked_in", "checked_out"].includes(data.operation)) {
      playSuccess();
      const counter = document.querySelector(data.operation === "checked_in" ? "#checked-in-total" : "#checked-out-total");
      counter.textContent = String(Number(counter.textContent || 0) + 1);
      addHistory(data);
      input.value = "";
      input.focus();
    }
  };

  const addHistory = (data) => {
    const tbody = document.querySelector("#attendance-history");
    if (!tbody || !data.name) return;
    const empty = tbody.querySelector("td[colspan]");
    if (empty) tbody.replaceChildren();
    const row = document.createElement("tr");
    const cells = [data.name, data.mod_id || "—", document.querySelector(".attendance-eyebrow").textContent.split("·").at(-1).trim() || "Event", data.operation === "checked_in" ? new Date(data.timestamp).toLocaleString() : "—", data.operation === "checked_out" ? new Date(data.timestamp).toLocaleString() : "—"];
    cells.forEach((value) => { const cell = document.createElement("td"); cell.textContent = value; row.append(cell); });
    tbody.prepend(row);
  };

  const submitCredential = async (credential, method = "manual", action = "scan") => {
    if (inFlight || root.dataset.readOnly === "true") return;
    inFlight = true;
    methodInput.value = method;
    const body = new FormData(form);
    body.set("credential", credential);
    body.set("method", method);
    body.set("action", action);
    try {
      const response = await fetch(endpoint, { method: "POST", body, headers: { "X-Requested-With": "XMLHttpRequest" } });
      let data = await response.json();
      if (action === "voice_lookup" && response.ok) {
        voiceModId = credential;
        voiceReview.hidden = false;
        voiceReview.textContent = `Recognized MOD ID: ${credential}. Member: ${data.name} · ${data.mod_id || "No permanent MOD ID"}. ${data.message}`;
        voiceConfirm.hidden = false;
      } else {
        if (data.operation === "review" && data.decision === "alternative_verification_required") {
          const note = window.prompt(`${data.message}\nDescribe how you independently verified this member's identity:`);
          if (note?.trim()) {
            body.set("verification_note", note.trim());
            body.set("action", "scan");
            const retry = await fetch(endpoint, { method: "POST", body, headers: { "X-Requested-With": "XMLHttpRequest" } });
            data = await retry.json();
          }
        }
        voiceReview.hidden = true;
        voiceConfirm.hidden = true;
        if (specialForm) {
          specialForm.hidden = !data.can_authorize_special;
          if (data.can_authorize_special && data.member_id) {
            specialForm.action = specialForm.dataset.actionTemplate.replace(/0\/$/, `${data.member_id}/`);
          }
        }
        showResult(data);
      }
      return data;
    } catch (_error) {
      showResult({ operation: "error", message: "Connection problem. Check the network and try again." });
    } finally {
      inFlight = false;
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const raw = input.value.trim();
    if (!raw) return;
    const isQr = /\/identity-cards\/verify\/[0-9a-f-]{36}/i.test(raw);
    submitCredential(raw, isQr ? "qr" : "manual");
  });

  voiceConfirm.addEventListener("click", () => {
    if (voiceModId && window.confirm(`Record attendance for the displayed member with MOD ID ${voiceModId}?`)) {
      submitCredential(voiceModId, "voice");
    }
  });

  const stopCamera = () => {
    if (stream) stream.getTracks().forEach((track) => track.stop());
    stream = undefined;
    video.hidden = true;
    if (cameraButton) cameraButton.textContent = "Open QR camera";
  };

  cameraButton?.addEventListener("click", async () => {
    if (stream) { stopCamera(); return; }
    if (!("BarcodeDetector" in window) || !navigator.mediaDevices?.getUserMedia) {
      cameraStatus.textContent = "Camera scanning is not supported here. Enter the permanent MOD ID instead.";
      return;
    }
    try {
      const detector = new BarcodeDetector({ formats: ["qr_code"] });
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
      video.srcObject = stream;
      video.hidden = false;
      cameraButton.textContent = "Close camera";
      await video.play();
      cameraStatus.textContent = "Camera ready. Hold an official membership QR code in view.";
      const scanFrame = async () => {
        if (!stream) return;
        if (!inFlight && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
          try {
            const codes = await detector.detect(video);
            const value = codes[0]?.rawValue?.trim();
            const now = Date.now();
            if (value) {
              lastSeenAt = now;
            }
            if (value && value !== lastCode) {
              lastCode = value;
              await submitCredential(value, "qr");
            } else if (!value && lastCode && now - lastSeenAt > 900) {
              lastCode = "";
            }
          } catch (_error) { cameraStatus.textContent = "Could not read that QR code. Adjust the camera or enter the MOD ID."; }
        }
        if (stream) window.setTimeout(scanFrame, 180);
      };
      scanFrame();
    } catch (_error) {
      stopCamera();
      cameraStatus.textContent = "Camera permission or access failed. Enter the MOD ID manually.";
    }
  });

  voiceButton?.addEventListener("click", () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) { cameraStatus.textContent = "Voice entry is unavailable in this browser. Enter the MOD ID manually."; return; }
    voiceRecognition = new SpeechRecognition();
    voiceRecognition.lang = "en-NG";
    voiceRecognition.interimResults = false;
    voiceRecognition.maxAlternatives = 1;
    voiceRecognition.onresult = (event) => {
      const spoken = event.results[0][0].transcript.trim().toUpperCase();
      const normalized = spoken.replace(/\bM\s*\.?\s*O\s*\.?\s*D\.?\b/g, "MOD")
        .replace(/\bZERO\b|\bOH\b/g, "0").replace(/\bONE\b/g, "1")
        .replace(/\bTWO\b/g, "2").replace(/\bTHREE\b/g, "3")
        .replace(/\bFOUR\b/g, "4").replace(/\bFIVE\b/g, "5")
        .replace(/\bSIX\b/g, "6").replace(/\bSEVEN\b/g, "7")
        .replace(/\bEIGHT\b/g, "8").replace(/\bNINE\b/g, "9")
        .replace(/\bSLASH\b/g, "/").replace(/\bDASH\b|\bHYPHEN\b/g, "-")
        .replace(/\bDOT\b|\bPOINT\b/g, ".").replace(/\s*([/.-])\s*/g, "$1")
        .replace(/\s+/g, "");
      input.value = normalized;
      submitCredential(normalized, "voice", "voice_lookup");
    };
    voiceRecognition.onerror = () => { cameraStatus.textContent = "Voice recognition failed. Enter the MOD ID manually."; };
    voiceRecognition.start();
    cameraStatus.textContent = "Listening for a permanent MOD ID…";
  });

  document.querySelector("#attendance-history-search")?.addEventListener("input", (event) => {
    const needle = event.target.value.toLocaleLowerCase();
    document.querySelectorAll("#attendance-history tr").forEach((row) => { row.hidden = !row.textContent.toLocaleLowerCase().includes(needle); });
  });
  window.addEventListener("pagehide", stopCamera);
})();
