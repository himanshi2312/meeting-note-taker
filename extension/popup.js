let recorder = null;
let chunks = [];
let mediaStream = null;
let recordingStartedAt = 0;

const statusEl = document.getElementById("status");

console.log("Popup loaded");

function setStatus(msg) {
  if (statusEl) statusEl.textContent = msg || "";
  console.log("Status:", msg);
  console.log("Status element:", statusEl);
}

function pickMimeType(stream) {
  const v = stream.getVideoTracks().length > 0;
  const order = v
    ? [
        "video/webm;codecs=vp9,opus",
        "video/webm;codecs=vp8,opus",
        "video/webm",
        "audio/webm;codecs=opus",
        "audio/webm",
      ]
    : ["audio/webm;codecs=opus", "audio/webm", "video/webm;codecs=vp9,opus", "video/webm"];
  for (const t of order) {
    if (MediaRecorder.isTypeSupported(t)) return t;
  }
  return "";
}

async function captureTabAudio() {
  if (!chrome.tabCapture || !chrome.tabCapture.capture) {
    throw new Error("tabCapture API unavailable");
  }
  const [activeTab] = await chrome.tabs.query({ active: true, currentWindow: true });
  console.log("Active tab:", activeTab);
  if (!activeTab || typeof activeTab.id !== "number") {
    throw new Error("No active tab found");
  }
  return new Promise((resolve, reject) => {
    chrome.tabCapture.capture(
      { audio: true, video: true, targetTabId: activeTab.id },
      (stream) => {
        const err = chrome.runtime.lastError;
        if (err) {
          reject(new Error(err.message || "tabCapture failed"));
          return;
        }
        if (!stream) {
          reject(new Error("No stream returned from tabCapture"));
          return;
        }
        resolve(stream);
      }
    );
  });
}

async function captureWithPickerFallback() {
  return navigator.mediaDevices.getDisplayMedia({
    video: true,
    audio: {
      echoCancellation: false,
      noiseSuppression: false,
      autoGainControl: false,
    },
  });
}

function prepareStreamTracks(stream) {
  stream.getAudioTracks().forEach((t) => {
    t.enabled = true;
  });
  stream.getVideoTracks().forEach((t) => {
    t.enabled = true;
  });
}

document.getElementById("start").onclick = async () => {
  chunks = [];
  setStatus("Trying tabCapture first…");
  try {
    mediaStream = await captureTabAudio();
  } catch (_) {
    try {
      setStatus("tabCapture blocked, choose Chrome Tab + Share tab audio…");
      mediaStream = await captureWithPickerFallback();
    } catch (fallbackErr) {
      setStatus("");
      alert(
        "Capture failed. In the picker choose Chrome Tab and enable Share tab audio. Details: " +
          ((fallbackErr && fallbackErr.message) || fallbackErr)
      );
      return;
    }
  }

  prepareStreamTracks(mediaStream);
  const displaySurface = mediaStream.getVideoTracks()[0]?.getSettings?.().displaySurface;
  if (displaySurface && displaySurface !== "browser") {
    mediaStream.getTracks().forEach((t) => t.stop());
    mediaStream = null;
    setStatus("");
    alert("Wrong source selected. Please choose Chrome Tab (not Window/Screen).");
    return;
  }
 

  const audioTracks = mediaStream.getAudioTracks();

  console.log("Audio tracks:", mediaStream.getAudioTracks());
  console.log("Video tracks:", mediaStream.getVideoTracks());

  if (!audioTracks.length) {
    mediaStream.getTracks().forEach((t) => t.stop());
    mediaStream = null;
    setStatus("");
    alert(
      "No audio track in capture. In the picker choose Chrome Tab and enable Share tab audio."
    );
    return;
  }

  const mimeType = pickMimeType(mediaStream);
  const options = mimeType ? { mimeType, audioBitsPerSecond: 128000 } : { audioBitsPerSecond: 128000 };
  try {
    recorder = new MediaRecorder(mediaStream, options);
  } catch (e) {
    alert("MediaRecorder error: " + (e && e.message ? e.message : e));
    mediaStream.getTracks().forEach((t) => t.stop());
    console.log(mediaStream.getTracks());
    mediaStream = null;
    setStatus("");
    return;
  }

  recorder.ondataavailable = (e) => {
    if (e.data && e.data.size > 0) chunks.push(e.data);
  };
  recorder.onstart = () => {
    recordingStartedAt = Date.now();
  };

  recorder.onstop = async () => {
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
    const blobType = recorder && recorder.mimeType ? recorder.mimeType : "video/webm";
    const blob = new Blob(chunks, { type: blobType });
    const durationMs = recordingStartedAt ? Date.now() - recordingStartedAt : 0;
    chunks = [];
    recorder = null;
    recordingStartedAt = 0;

    if (!blob.size) {
      setStatus(
        "No data recorded. Use Chrome Tab + Share tab audio, or click the meeting tab before Start."
      );
      return;
    }
    if (durationMs < 2000) {
      setStatus("Recording too short — try at least 5 seconds while someone is speaking.");
      return;
    }

    const formData = new FormData();
    const ext = blobType.includes("mp4") ? "mp4" : "webm";
    formData.append("file", blob, `meeting.${ext}`);

    setStatus(
      `Uploading ${(blob.size / 1024 / 1024).toFixed(2)} MB (~${Math.round(
        durationMs / 1000
      )}s)…`
    );
    try {
      const res = await fetch("https://ai-notetaker-4vq4.onrender.com/upload", {
        method: "POST",
        body: formData,
      });
      let data = null;
      try {
        data = await res.json();
      } catch (_) {
        /* ignore */
      }
      if (!res.ok) {
        const detail =
          data && (data.detail || data.message)
            ? JSON.stringify(data.detail || data.message)

            : res.statusText;
        setStatus("");
        alert("Upload failed: " + detail);
        return;
      }
      setStatus("Done. Open Streamlit → Load latest capture result.");
    } catch (err) {
      setStatus("");
      alert("Network error — is the server running? " + (err.message || err));
    }
  };

  try {
    recorder.start(1000);
  } catch (e) {
    alert("Could not start recorder: " + (e && e.message ? e.message : e));
    mediaStream.getTracks().forEach((t) => t.stop());
    mediaStream = null;
    setStatus("");
    return;
  }
  setStatus("Recording… speak in the meeting, then Stop.");
};

document.getElementById("stop").onclick = () => {
  if (!recorder || recorder.state === "inactive") {
    setStatus("Not recording.");
    return;
  }
  try {
    if (recorder.state === "recording") recorder.requestData();
  } catch (_) {
    /* ignore */
  }
  setTimeout(() => {
    try {
      if (recorder && recorder.state !== "inactive") recorder.stop();
    } catch (e) {
      setStatus("Stop failed: " + (e && e.message ? e.message : e));
    }
  }, 150);
};
