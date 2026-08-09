(function () {
  const video = document.getElementById("camera-feed");
  const permissionStatus = document.getElementById("permission-status");

  let latestPosition = null;

  function watchLocation() {
    if (!("geolocation" in navigator)) {
      permissionStatus.textContent = "Geolocation not supported by this browser.";
      return;
    }
    navigator.geolocation.watchPosition(
      (pos) => {
        latestPosition = pos.coords;
      },
      (err) => {
        console.warn("Geolocation error:", err.message);
      },
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 10000 }
    );
  }

  async function startCamera() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: 640, height: 480, facingMode: "user" },
        audio: false,
      });
      video.srcObject = stream;
      permissionStatus.textContent = "Camera connected. Watching for a driver…";
      watchLocation();
    } catch (err) {
      console.error("Camera access failed:", err);
      permissionStatus.textContent =
        "Camera access denied or unavailable. Grant camera permission and reload this page.";
    }
  }

  window.driverDrowsinessApp = window.driverDrowsinessApp || {};
  window.driverDrowsinessApp.getLatestPosition = () => latestPosition;

  startCamera();
})();
