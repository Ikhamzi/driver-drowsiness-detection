(function () {
  const video = document.getElementById("camera-feed");
  const FRAME_INTERVAL_MS = 100; // ~10fps
  const GEO_INTERVAL_MS = 5000;
  const MAX_RECONNECT_DELAY_MS = 10000;

  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");

  let socket = null;
  let frameTimer = null;
  let geoTimer = null;
  let reconnectDelay = 1000;
  let reconnectTimer = null;
  let unloading = false;

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const query = window.DEMO_MODE ? "?demo=1" : "";
    socket = new WebSocket(`${proto}://${location.host}/ws/monitor${query}`);
    socket.binaryType = "arraybuffer";

    socket.addEventListener("open", () => {
      console.log("[ws] connected");
      reconnectDelay = 1000; // reset backoff after a successful connection
      startStreaming();
    });

    socket.addEventListener("message", (event) => {
      if (typeof event.data !== "string") return;
      try {
        const payload = JSON.parse(event.data);
        window.driverDrowsinessApp?.handleServerMessage?.(payload);
      } catch (err) {
        console.warn("[ws] malformed message", err);
      }
    });

    socket.addEventListener("close", (event) => {
      console.log("[ws] closed", event.code);
      stopStreaming();

      if (unloading) return;

      if (event.code === 4401) {
        // session expired/invalid -- reconnecting won't help, send the driver back to login
        window.location.href = "/login";
        return;
      }

      reconnectTimer = setTimeout(connect, reconnectDelay);
      reconnectDelay = Math.min(reconnectDelay * 2, MAX_RECONNECT_DELAY_MS);
    });

    socket.addEventListener("error", (event) => {
      console.error("[ws] error", event);
    });
  }

  function sendFrame() {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    if (!video.videoWidth) return;

    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    canvas.toBlob(
      (blob) => {
        if (blob && socket && socket.readyState === WebSocket.OPEN) {
          blob.arrayBuffer().then((buf) => socket.send(buf));
        }
      },
      "image/jpeg",
      0.7
    );
  }

  function sendGeo() {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    const pos = window.driverDrowsinessApp?.getLatestPosition?.();
    if (!pos) return;
    socket.send(JSON.stringify({ type: "geo", lat: pos.latitude, lng: pos.longitude }));
  }

  function startStreaming() {
    frameTimer = setInterval(sendFrame, FRAME_INTERVAL_MS);
    sendGeo(); // don't wait a full interval for the first fix — a face can be detected within ~1s
    geoTimer = setInterval(sendGeo, GEO_INTERVAL_MS);
  }

  function stopStreaming() {
    clearInterval(frameTimer);
    clearInterval(geoTimer);
  }

  window.addEventListener("beforeunload", () => {
    unloading = true;
    clearTimeout(reconnectTimer);
  });

  window.driverDrowsinessApp = window.driverDrowsinessApp || {};
  window.driverDrowsinessApp.getSocket = () => socket;

  connect();
})();
