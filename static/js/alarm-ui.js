(function () {
  const tripChip = document.getElementById("trip-status-chip");
  const timerEl = document.getElementById("trip-timer");
  const badge = document.getElementById("driver-status-badge");
  const badgeText = document.getElementById("driver-status-text");
  const flashOverlay = document.getElementById("flash-overlay");
  const alarmAudio = document.getElementById("alarm-audio");

  let timerInterval = null;
  let tripStartedAt = null;

  const STATUS_LABELS = {
    awake: "Awake",
    warning: "Warning – Yawning",
    drowsy: "Drowsy Alert",
  };

  function formatElapsed(ms) {
    const totalSeconds = Math.floor(ms / 1000);
    const minutes = Math.floor(totalSeconds / 60).toString().padStart(2, "0");
    const seconds = (totalSeconds % 60).toString().padStart(2, "0");
    return `${minutes}:${seconds}`;
  }

  function startTimer() {
    tripStartedAt = Date.now();
    stopTimer();
    timerInterval = setInterval(() => {
      timerEl.textContent = formatElapsed(Date.now() - tripStartedAt);
    }, 1000);
  }

  function stopTimer() {
    if (timerInterval) {
      clearInterval(timerInterval);
      timerInterval = null;
    }
  }

  function setDriverStatus(status) {
    badge.className = "driver-status-badge " + status;
    badgeText.textContent = STATUS_LABELS[status] || status;

    if (status === "drowsy") {
      flashOverlay.classList.add("active");
      alarmAudio.currentTime = 0;
      alarmAudio.loop = true;
      alarmAudio.play().catch((err) => console.warn("Could not play alarm audio:", err));
    } else {
      flashOverlay.classList.remove("active");
      alarmAudio.pause();
    }
  }

  function handleServerMessage(payload) {
    switch (payload.type) {
      case "trip_started":
        tripChip.textContent = "Trip in progress";
        tripChip.classList.add("trip-active");
        startTimer();
        break;

      case "status":
        setDriverStatus(payload.driver_status);
        break;

      case "alert":
        setDriverStatus("drowsy");
        break;

      case "trip_ended":
        tripChip.textContent = "Waiting for driver";
        tripChip.classList.remove("trip-active");
        stopTimer();
        timerEl.textContent = "00:00";
        badge.className = "driver-status-badge neutral";
        badgeText.textContent = "No driver detected";
        flashOverlay.classList.remove("active");
        alarmAudio.pause();
        break;

      default:
        console.log("[ws] unhandled message", payload);
    }
  }

  window.driverDrowsinessApp = window.driverDrowsinessApp || {};
  window.driverDrowsinessApp.handleServerMessage = handleServerMessage;
})();
