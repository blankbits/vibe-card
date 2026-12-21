(() => {
  // ---------------- Subtle Snowfall Canvas ----------------
  const snowCanvas = document.getElementById("snow-canvas");
  const toggleSnowBtn = document.getElementById("toggle-snow-btn");
  const prefersReduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let snowRunning = !prefersReduced;
  let rafId = null;

  if (snowCanvas && snowCanvas.getContext) {
    const ctx = snowCanvas.getContext("2d");
    const flakes = [];
    const flakeCount = 46;

    const resize = () => {
      snowCanvas.width = window.innerWidth;
      snowCanvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener("resize", resize);

    for (let i = 0; i < flakeCount; i++) {
      flakes.push({
        x: Math.random() * window.innerWidth,
        y: Math.random() * window.innerHeight,
        r: 1.1 + Math.random() * 2.3,
        speed: 0.35 + Math.random() * 0.7,
        drift: (Math.random() - 0.5) * 0.45,
        alpha: 0.2 + Math.random() * 0.42,
        warm: i % 5 === 0,
      });
    }

    const drawSnow = () => {
      if (!snowRunning) return;
      ctx.clearRect(0, 0, snowCanvas.width, snowCanvas.height);
      for (const f of flakes) {
        f.y += f.speed;
        f.x += f.drift + Math.sin(f.y * 0.01) * 0.25;
        if (f.y > snowCanvas.height + 6) {
          f.y = -6;
          f.x = Math.random() * snowCanvas.width;
        }
        if (f.x > snowCanvas.width + 6) f.x = -6;
        if (f.x < -6) f.x = snowCanvas.width + 6;
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fillStyle = f.warm
          ? `rgba(235, 213, 162, ${f.alpha})`
          : `rgba(255, 252, 245, ${f.alpha})`;
        ctx.fill();
      }
      rafId = window.requestAnimationFrame(drawSnow);
    };

    if (snowRunning) {
      drawSnow();
    } else if (toggleSnowBtn) {
      toggleSnowBtn.textContent = "Enable Snow";
      toggleSnowBtn.setAttribute("aria-pressed", "true");
    }

    if (toggleSnowBtn) {
      toggleSnowBtn.addEventListener("click", () => {
        snowRunning = !snowRunning;
        toggleSnowBtn.textContent = snowRunning ? "Pause Snow" : "Enable Snow";
        toggleSnowBtn.setAttribute("aria-pressed", String(!snowRunning));
        if (snowRunning) {
          drawSnow();
        } else {
          if (rafId) window.cancelAnimationFrame(rafId);
          ctx.clearRect(0, 0, snowCanvas.width, snowCanvas.height);
        }
      });
    }
  }

  // ---------------- Interactive Wax-Sealed Card ----------------
  const experience = document.getElementById("card-experience");
  if (experience) {
    const slug = experience.dataset.cardSlug || "";
    const token = experience.dataset.recipientToken || "";
    const previewMode = experience.dataset.previewMode === "true";

    const envelopeStage = document.getElementById("envelope-stage");
    const envelope = document.getElementById("envelope");
    const waxSealBtn = document.getElementById("wax-seal-btn");
    const openedStage = document.getElementById("opened-stage");
    const replayBtn = document.getElementById("replay-envelope-btn");
    const videoPlayer = document.getElementById("card-video-player");

    let openedReceiptSent = false;
    let videoReceiptSent = false;
    let isOpening = false;

    const sendReceipt = (eventName) => {
      if (!slug || !token || previewMode) return;
      if (eventName === "opened" && openedReceiptSent) return;
      if (eventName === "video_watched" && videoReceiptSent) return;

      if (eventName === "opened") openedReceiptSent = true;
      if (eventName === "video_watched") videoReceiptSent = true;

      fetch(`/api/cards/${encodeURIComponent(slug)}/receipt`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, event: eventName }),
        keepalive: true,
      }).catch(() => {});
    };

    const openEnvelope = () => {
      if (isOpening || !envelope || !envelopeStage || !openedStage) return;
      isOpening = true;
      sendReceipt("opened");
      envelope.classList.add("is-opening");

      const delay = prefersReduced ? 40 : 880;
      window.setTimeout(() => {
        envelopeStage.classList.add("is-dismissing");
        window.setTimeout(() => {
          envelopeStage.classList.add("hidden");
          envelopeStage.classList.remove("is-dismissing");
          openedStage.classList.remove("hidden");
          if (replayBtn) replayBtn.classList.remove("hidden");
          window.scrollTo({ top: 0, behavior: prefersReduced ? "auto" : "smooth" });
        }, prefersReduced ? 10 : 340);
      }, delay);
    };

    if (waxSealBtn) {
      waxSealBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        openEnvelope();
      });
    }

    if (envelope) {
      envelope.addEventListener("click", openEnvelope);
    }

    if (replayBtn) {
      replayBtn.addEventListener("click", () => {
        isOpening = false;
        if (envelope) envelope.classList.remove("is-opening");
        if (openedStage) openedStage.classList.add("hidden");
        if (envelopeStage) envelopeStage.classList.remove("hidden");
        replayBtn.classList.add("hidden");
      });
    }

    if (videoPlayer) {
      videoPlayer.addEventListener("play", () => sendReceipt("video_watched"));
    }

    // If URL hash points directly to #guestbook (non-HTMX redirect fallback), show opened card immediately
    if (window.location.hash === "#guestbook" && envelopeStage && openedStage) {
      envelopeStage.classList.add("hidden");
      openedStage.classList.remove("hidden");
      if (replayBtn) replayBtn.classList.remove("hidden");
    }
  }

  // ---------------- Copy Helpers in Admin Studio ----------------
  const copyText = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const temp = document.createElement("textarea");
      temp.value = text;
      temp.style.position = "fixed";
      temp.style.opacity = "0";
      document.body.appendChild(temp);
      temp.select();
      document.execCommand("copy");
      document.body.removeChild(temp);
    }
  };

  document.querySelectorAll(".copy-link-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const url = btn.getAttribute("data-copy-url");
      if (!url) return;
      const original = btn.textContent;
      await copyText(url);
      btn.textContent = "Copied!";
      window.setTimeout(() => {
        btn.textContent = original;
      }, 1600);
    });
  });

  document.querySelectorAll(".copy-target-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const targetId = btn.getAttribute("data-copy-target");
      const el = targetId ? document.getElementById(targetId) : null;
      if (!el) return;
      const text = el.textContent || "";
      const original = btn.textContent;
      await copyText(text.trim());
      btn.textContent = "Copied!";
      window.setTimeout(() => {
        btn.textContent = original;
      }, 1600);
    });
  });
})();
