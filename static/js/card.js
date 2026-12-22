(() => {
  // ---------------- Realistic Crystalline Snowfall Canvas ----------------
  const snowCanvas = document.getElementById("snow-canvas");
  const toggleSnowBtn = document.getElementById("toggle-snow-btn");
  const prefersReduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let snowRunning = !prefersReduced;
  let rafId = null;

  if (snowCanvas && snowCanvas.getContext) {
    const ctx = snowCanvas.getContext("2d");
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    let viewW = window.innerWidth;
    let viewH = window.innerHeight;

    const resize = () => {
      viewW = window.innerWidth;
      viewH = window.innerHeight;
      snowCanvas.width = Math.floor(viewW * dpr);
      snowCanvas.height = Math.floor(viewH * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    window.addEventListener("resize", resize);

    // Pre-render 3 distinct, clearly legible 6-fold crystal shapes in winter white & soft champagne gold
    const createFlakeSprite = (variant, strokeColor) => {
      const logicalSize = 64;
      const off = document.createElement("canvas");
      off.width = logicalSize * dpr;
      off.height = logicalSize * dpr;
      const octx = off.getContext("2d");
      octx.scale(dpr, dpr);
      octx.translate(logicalSize / 2, logicalSize / 2);
      octx.strokeStyle = strokeColor;
      octx.fillStyle = strokeColor;
      octx.lineCap = "round";
      octx.lineJoin = "round";
      octx.shadowColor = "rgba(18, 38, 58, 0.22)";
      octx.shadowBlur = 2;

      const r = 25;
      for (let i = 0; i < 6; i++) {
        octx.save();
        octx.rotate((i * Math.PI) / 3);
        octx.lineWidth = variant === 2 ? 2.6 : 3.0;

        // Main crystal arm
        octx.beginPath();
        octx.moveTo(0, 0);
        octx.lineTo(0, -r);
        octx.stroke();

        if (variant === 0) {
          // Classic dendrite with two pronounced V-branches
          octx.lineWidth = 2.4;
          octx.beginPath();
          octx.moveTo(-7.8, -r * 0.78);
          octx.lineTo(0, -r * 0.52);
          octx.lineTo(7.8, -r * 0.78);
          octx.moveTo(-5.2, -r * 0.44);
          octx.lineTo(0, -r * 0.24);
          octx.lineTo(5.2, -r * 0.44);
          octx.stroke();
        } else if (variant === 1) {
          // Hexagonal star crystal with outer chevrons and inner ring
          octx.lineWidth = 2.4;
          octx.beginPath();
          octx.moveTo(-7.2, -r * 0.8);
          octx.lineTo(0, -r * 0.56);
          octx.lineTo(7.2, -r * 0.8);
          octx.stroke();
          octx.lineWidth = 2.1;
          octx.beginPath();
          octx.moveTo(0, -r * 0.36);
          octx.lineTo(r * 0.36 * Math.sin(Math.PI / 3), -r * 0.36 * Math.cos(Math.PI / 3));
          octx.stroke();
        } else {
          // Crisp minimalist 6-point star with single bold V-chevrons
          octx.lineWidth = 2.3;
          octx.beginPath();
          octx.moveTo(-6.6, -r * 0.76);
          octx.lineTo(0, -r * 0.5);
          octx.lineTo(6.6, -r * 0.76);
          octx.stroke();
        }
        octx.restore();
      }

      octx.beginPath();
      octx.arc(0, 0, 2.8, 0, Math.PI * 2);
      octx.fill();
      return off;
    };

    const whiteSprites = [0, 1, 2].map((v) => createFlakeSprite(v, "rgba(255, 253, 250, 0.98)"));
    const goldSprites = [0, 1, 2].map((v) => createFlakeSprite(v, "rgba(247, 232, 190, 0.95)"));

    const flakeCount = viewW < 640 ? 32 : 48;
    const spawnFlake = (randomY) => {
      const depth = 0.3 + Math.random() * 0.7; // 0.3 (far) -> 1.0 (near)
      const warm = Math.random() < 0.18;
      const spriteSet = warm ? goldSprites : whiteSprites;
      return {
        x: Math.random() * (viewW + 80) - 40,
        y: randomY ? Math.random() * viewH : -28 - Math.random() * 44,
        depth,
        size: (12 + depth * 18) * (0.9 + Math.random() * 0.2), // ~14px to ~32px clearly legible crystals
        vy: 14 + depth * 24 + Math.random() * 6, // gentle terminal velocity (px/s)
        flutterAmp: 12 + (1 - depth) * 14 + Math.random() * 14, // aerodynamic lateral sway (px/s)
        flutterFreq: 0.55 + Math.random() * 0.85,
        phase: Math.random() * Math.PI * 2,
        angle: Math.random() * Math.PI * 2,
        spin: (Math.random() - 0.5) * (0.45 + (1 - depth) * 0.5), // rad/s
        tiltPhase: Math.random() * Math.PI * 2,
        tiltSpeed: 0.4 + Math.random() * 0.85,
        alpha: 0.36 + depth * 0.56,
        sprite: spriteSet[Math.floor(Math.random() * spriteSet.length)],
      };
    };

    const flakes = Array.from({ length: flakeCount }, () => spawnFlake(true));
    let lastTime = performance.now();
    let elapsed = 0;

    const drawSnow = (now) => {
      if (!snowRunning) return;
      const dt = Math.min((now - lastTime) / 1000, 0.05);
      lastTime = now;
      elapsed += dt;

      // Smoothly shifting ambient winter breeze (px/s)
      const wind = Math.sin(elapsed * 0.22) * 14 + Math.sin(elapsed * 0.61 + 1.3) * 6;

      ctx.clearRect(0, 0, viewW, viewH);
      for (const f of flakes) {
        f.phase += f.flutterFreq * dt;
        f.tiltPhase += f.tiltSpeed * dt;
        f.angle += f.spin * dt;

        // Realistic leaf/crystal flutter: slows slightly at the peaks of each horizontal swing
        const swayVelocity = Math.sin(f.phase) * f.flutterAmp;
        const verticalDragMod = 1 - 0.16 * Math.cos(f.phase * 2);

        f.x += (swayVelocity + wind * (0.45 + 0.55 * f.depth)) * dt;
        f.y += f.vy * verticalDragMod * dt;

        if (f.y > viewH + f.size + 12) {
          Object.assign(f, spawnFlake(false));
        }
        if (f.x > viewW + f.size + 24) f.x = -f.size - 16;
        if (f.x < -f.size - 24) f.x = viewW + f.size + 16;

        // Subtle 3D tumbling perspective foreshortening as the crystal glides
        const tiltScaleX = 0.72 + 0.28 * Math.cos(f.tiltPhase);
        const half = f.size / 2;

        ctx.save();
        ctx.globalAlpha = f.alpha;
        ctx.translate(f.x, f.y);
        ctx.rotate(f.angle);
        ctx.scale(tiltScaleX, 1);
        ctx.drawImage(f.sprite, -half, -half, f.size, f.size);
        ctx.restore();
      }
      rafId = window.requestAnimationFrame(drawSnow);
    };

    if (snowRunning) {
      lastTime = performance.now();
      rafId = window.requestAnimationFrame(drawSnow);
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
          lastTime = performance.now();
          rafId = window.requestAnimationFrame(drawSnow);
        } else {
          if (rafId) window.cancelAnimationFrame(rafId);
          ctx.clearRect(0, 0, viewW, viewH);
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

  // ---------------- Immediate Photo Upload in Sender Studio ----------------
  const photoInput = document.getElementById("photo-file");
  const photoThumb = document.getElementById("photo-thumb-preview");
  const photoStatus = document.getElementById("photo-upload-status");
  const uploadedPhotoKeyInput = document.getElementById("uploaded-photo-key");
  const saveCardBtn = document.getElementById("save-card-btn");

  if (photoInput && photoStatus) {
    let uploadSeq = 0;
    let activeObjectUrl = null;

    const setStatus = (text, stateClass) => {
      photoStatus.textContent = text;
      photoStatus.className = `upload-status ${stateClass}`;
    };

    photoInput.addEventListener("change", async () => {
      const file = photoInput.files && photoInput.files[0];
      if (!file) return;

      const seq = ++uploadSeq;
      const uploadUrl = photoInput.getAttribute("data-upload-url") || "/admin/uploads/photo";
      const cardSlug = photoInput.getAttribute("data-card-slug") || "";

      if (photoThumb) {
        if (activeObjectUrl) URL.revokeObjectURL(activeObjectUrl);
        activeObjectUrl = URL.createObjectURL(file);
        photoThumb.src = activeObjectUrl;
        photoThumb.classList.remove("hidden");
      }

      setStatus(`Uploading ${file.name}…`, "is-uploading");
      if (saveCardBtn) saveCardBtn.disabled = true;

      const formData = new FormData();
      formData.append("photo_file", file);
      if (cardSlug) formData.append("card_slug", cardSlug);

      try {
        const res = await fetch(uploadUrl, {
          method: "POST",
          body: formData,
          credentials: "same-origin",
        });
        const data = await res.json().catch(() => ({ ok: false, error: "Upload failed" }));
        if (seq !== uploadSeq) return;

        if (!res.ok || !data.ok) {
          setStatus(data.error || "Could not upload photo. Please try again.", "is-error");
          return;
        }

        if (uploadedPhotoKeyInput) {
          uploadedPhotoKeyInput.value = data.photo_key || "";
        }
        if (photoThumb && data.photo_url) {
          photoThumb.src = data.photo_url;
          photoThumb.classList.remove("hidden");
        }
        // Clear file input so clicking Save doesn't upload the same photo a second time
        photoInput.value = "";
        setStatus(
          data.persisted_to_card
            ? "Photo uploaded and saved to card."
            : "Photo uploaded — click Create Holiday Card to finish.",
          "is-success"
        );
      } catch {
        if (seq !== uploadSeq) return;
        setStatus("Network error while uploading photo. Please try again.", "is-error");
      } finally {
        if (seq === uploadSeq && saveCardBtn) {
          saveCardBtn.disabled = false;
        }
      }
    });
  }
})();

