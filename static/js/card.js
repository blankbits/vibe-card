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
    const flakeCount = 48;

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
        r: 1.1 + Math.random() * 2.4,
        speed: 0.35 + Math.random() * 0.75,
        drift: (Math.random() - 0.5) * 0.45,
        alpha: 0.2 + Math.random() * 0.45,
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
        ctx.fillStyle = `rgba(255, 252, 245, ${f.alpha})`;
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

    const stationeryCard = document.getElementById("stationery-card");
    const tabFront = document.getElementById("tab-front");
    const tabBack = document.getElementById("tab-back");
    const flipToBackBtn = document.getElementById("flip-to-back-btn");
    const flipToFrontBtn = document.getElementById("flip-to-front-btn");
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

    const setFlipped = (flipped) => {
      if (!stationeryCard) return;
      stationeryCard.classList.toggle("is-flipped", flipped);
      if (tabFront && tabBack) {
        tabFront.classList.toggle("active", !flipped);
        tabFront.setAttribute("aria-selected", String(!flipped));
        tabBack.classList.toggle("active", flipped);
        tabBack.setAttribute("aria-selected", String(flipped));
      }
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
          setFlipped(false);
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
      envelope.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openEnvelope();
        }
      });
    }

    if (replayBtn) {
      replayBtn.addEventListener("click", () => {
        isOpening = false;
        if (envelope) envelope.classList.remove("is-opening");
        if (openedStage) openedStage.classList.add("hidden");
        if (envelopeStage) envelopeStage.classList.remove("hidden");
        replayBtn.classList.add("hidden");
        setFlipped(false);
      });
    }

    if (tabFront) tabFront.addEventListener("click", () => setFlipped(false));
    if (tabBack) tabBack.addEventListener("click", () => setFlipped(true));
    if (flipToBackBtn) flipToBackBtn.addEventListener("click", () => setFlipped(true));
    if (flipToFrontBtn) flipToFrontBtn.addEventListener("click", () => setFlipped(false));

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

  // ---------------- Copy Link Buttons in Admin Studio ----------------
  document.querySelectorAll(".copy-link-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const url = btn.getAttribute("data-copy-url");
      if (!url) return;
      const original = btn.textContent;
      try {
        await navigator.clipboard.writeText(url);
        btn.textContent = "Copied!";
      } catch {
        const temp = document.createElement("input");
        temp.value = url;
        document.body.appendChild(temp);
        temp.select();
        document.execCommand("copy");
        document.body.removeChild(temp);
        btn.textContent = "Copied!";
      }
      window.setTimeout(() => {
        btn.textContent = original;
      }, 1600);
    });
  });
})();
