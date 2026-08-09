(function () {
  const form = document.getElementById("emergency-contact-form");
  const input = document.getElementById("emergency-contact-input");

  async function loadProfile() {
    const res = await fetch("/auth/me");
    if (!res.ok) return;
    const data = await res.json();
    input.value = data.emergency_contact_number || "";
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await fetch("/auth/me", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ emergency_contact_number: input.value || null }),
    });
  });

  function formatDuration(seconds) {
    if (seconds == null) return "—";
    const m = Math.floor(seconds / 60);
    const s = seconds % 60;
    return `${m}m ${s}s`;
  }

  function formatLocation(lat, lng) {
    if (lat == null || lng == null) return "—";
    return `${lat.toFixed(4)}, ${lng.toFixed(4)}`;
  }

  async function loadTrips() {
    const res = await fetch("/trips");
    if (!res.ok) return;
    const trips = await res.json();

    const tbody = document.getElementById("trips-body");
    const empty = document.getElementById("trips-empty");

    if (trips.length === 0) {
      tbody.innerHTML = "";
      empty.style.display = "block";
      return;
    }
    empty.style.display = "none";

    tbody.innerHTML = trips
      .map(
        (t) => `
      <tr>
        <td>${t.started_at ? new Date(t.started_at).toLocaleString() : "—"}</td>
        <td>${formatDuration(t.duration_seconds)}</td>
        <td>${formatDuration(t.webcam_active_seconds)}</td>
        <td>${t.status}</td>
        <td>${t.had_alert ? "Yes" : "No"}</td>
        <td>${formatLocation(t.start_latitude, t.start_longitude)}</td>
        <td>${formatLocation(t.end_latitude, t.end_longitude)}</td>
      </tr>
    `
      )
      .join("");
  }

  loadProfile();
  loadTrips();
})();
