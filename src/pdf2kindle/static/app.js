// Progress polling for a running Conversion, and a friendlier file picker.
(() => {
  const timeLeft = (s) => {
    if (s.status !== "processing" || !s.total) return "";
    if (s.done >= s.total) return "· finishing…";
    if (s.remaining === undefined) return "· estimating time left…";
    const minutes = Math.round(s.remaining / 60);
    if (minutes < 1) return "· less than a minute left";
    if (minutes < 60) return `· about ${minutes} min left`;
    return `· about ${Math.floor(minutes / 60)} h ${minutes % 60} min left`;
  };

  const progress = document.getElementById("progress");
  if (progress) {
    const poll = async () => {
      try {
        const res = await fetch(progress.dataset.statusUrl, { cache: "no-store" });
        const s = await res.json();
        document.getElementById("status").textContent = s.status;
        document.getElementById("count").textContent = `${s.done} / ${s.total || "?"} pages`;
        document.getElementById("remaining").textContent = timeLeft(s);
        const bar = document.getElementById("bar");
        bar.max = s.total || 1;
        bar.value = s.done;
        if (s.status === "ready" || s.status === "failed") return location.reload();
      } catch (_) { /* server restarting; try again */ }
      setTimeout(poll, 1000);
    };
    poll();
  }

  for (const row of document.querySelectorAll("tr[data-status-url]")) {
    const poll = async () => {
      try {
        const res = await fetch(row.dataset.statusUrl, { cache: "no-store" });
        if (res.status === 404) return row.remove(); // deleted in another tab
        const s = await res.json();
        const badge = row.querySelector(".badge");
        badge.textContent = s.status;
        badge.className = `badge ${s.status}`;
        row.querySelector(".count").textContent = `${s.done}/${s.total}`;
        row.querySelector(".remaining").textContent = timeLeft(s).replace("· ", "");
        if (s.status === "ready" || s.status === "failed") return;
      } catch (_) { /* server restarting; try again */ }
      setTimeout(poll, 2000);
    };
    poll();
  }

  const file = document.getElementById("file");
  if (file) {
    const label = document.getElementById("file-label");
    file.addEventListener("change", () => {
      label.textContent = file.files[0] ? file.files[0].name : "Choose a PDF or drop it here";
    });
  }

  const build = document.getElementById("build");
  if (build) {
    build.form.addEventListener("submit", (e) => {
      if (e.submitter === build) {
        setTimeout(() => { build.disabled = true; build.textContent = "Building…"; });
      }
    });
  }
})();
