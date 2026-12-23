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

  // ---------------- Fullscreen Photo Zoom Lightbox ----------------
  const lightbox = document.getElementById("photo-lightbox");
  const lightboxStage = document.getElementById("lightbox-stage");
  const lightboxImg = document.getElementById("lightbox-img");
  const photoTrigger = document.getElementById("card-photo-trigger");
  const photoZoomBtn = document.getElementById("photo-zoom-btn");
  const closeBtn = document.getElementById("lightbox-close-btn");
  const zoomInBtn = document.getElementById("lightbox-zoom-in");
  const zoomOutBtn = document.getElementById("lightbox-zoom-out");
  const zoomResetBtn = document.getElementById("lightbox-zoom-reset");

  if (lightbox && lightboxStage && lightboxImg && (photoTrigger || photoZoomBtn)) {
    const MIN_SCALE = 1;
    const MAX_SCALE = 4;
    const CLICK_ZOOM_SCALE = 2.5;

    let isOpen = false;
    let scale = 1;
    let tx = 0;
    let ty = 0;
    let swipeOffsetY = 0;
    let lastFocused = null;
    let lastTapTime = 0;
    let lastTapX = 0;
    let lastTapY = 0;

    const pointers = new Map();
    let dragStart = null;
    let pinchStart = null;
    let hadPinch = false;

    const clamp = (val, min, max) => Math.max(min, Math.min(max, val));

    const clampPan = (nextScale, nextTx, nextTy) => {
      if (nextScale <= 1) return { tx: 0, ty: 0 };
      const stageRect = lightboxStage.getBoundingClientRect();
      const baseW = lightboxImg.offsetWidth || 0;
      const baseH = lightboxImg.offsetHeight || 0;
      const maxTx = Math.max(0, (baseW * nextScale - stageRect.width) / 2);
      const maxTy = Math.max(0, (baseH * nextScale - stageRect.height) / 2);
      return {
        tx: clamp(nextTx, -maxTx, maxTx),
        ty: clamp(nextTy, -maxTy, maxTy),
      };
    };

    const renderTransform = (interacting = false) => {
      lightboxImg.classList.toggle("is-interacting", interacting);
      lightboxImg.classList.toggle("is-zoomed", scale > 1.01);
      const yOffset = scale <= 1 ? swipeOffsetY : ty;
      lightboxImg.style.transform = `translate3d(${tx}px, ${yOffset}px, 0) scale(${scale})`;

      if (scale <= 1 && swipeOffsetY > 0) {
        const fade = clamp(1 - swipeOffsetY / 360, 0.35, 1);
        lightbox.style.backgroundColor = `rgba(10, 16, 22, ${0.92 * fade})`;
      } else {
        lightbox.style.backgroundColor = "";
      }

      if (zoomResetBtn) zoomResetBtn.textContent = `${Math.round(scale * 100)}%`;
      if (zoomOutBtn) zoomOutBtn.disabled = scale <= MIN_SCALE + 0.01;
      if (zoomInBtn) zoomInBtn.disabled = scale >= MAX_SCALE - 0.01;
    };

    const zoomToPoint = (targetScale, clientX, clientY, interacting = false) => {
      const nextScale = clamp(targetScale, MIN_SCALE, MAX_SCALE);
      if (nextScale <= 1.01) {
        scale = 1;
        tx = 0;
        ty = 0;
        renderTransform(interacting);
        return;
      }
      const stageRect = lightboxStage.getBoundingClientRect();
      const cx = stageRect.left + stageRect.width / 2;
      const cy = stageRect.top + stageRect.height / 2;
      const ox = clientX - cx;
      const oy = clientY - cy;
      const ix = (ox - tx) / scale;
      const iy = (oy - ty) / scale;
      const clamped = clampPan(nextScale, ox - ix * nextScale, oy - iy * nextScale);
      scale = nextScale;
      tx = clamped.tx;
      ty = clamped.ty;
      renderTransform(interacting);
    };

    const zoomAroundCenter = (targetScale) => {
      const stageRect = lightboxStage.getBoundingClientRect();
      zoomToPoint(
        targetScale,
        stageRect.left + stageRect.width / 2,
        stageRect.top + stageRect.height / 2,
        false
      );
    };

    const openLightbox = () => {
      if (isOpen) return;
      isOpen = true;
      lastFocused = document.activeElement;
      scale = 1;
      tx = 0;
      ty = 0;
      swipeOffsetY = 0;
      pointers.clear();
      dragStart = null;
      pinchStart = null;
      lightbox.classList.remove("hidden");
      document.body.style.overflow = "hidden";
      renderTransform(true);
      window.requestAnimationFrame(() => {
        lightbox.classList.add("is-open");
        if (closeBtn) closeBtn.focus();
      });
    };

    const closeLightbox = () => {
      if (!isOpen) return;
      isOpen = false;
      pointers.clear();
      dragStart = null;
      pinchStart = null;
      swipeOffsetY = 0;
      lightbox.classList.remove("is-open");
      document.body.style.overflow = "";
      window.setTimeout(() => {
        if (!isOpen) {
          lightbox.classList.add("hidden");
          lightbox.style.backgroundColor = "";
          scale = 1;
          tx = 0;
          ty = 0;
          renderTransform(true);
        }
      }, prefersReduced ? 10 : 210);
      if (lastFocused && typeof lastFocused.focus === "function") {
        lastFocused.focus();
      }
    };

    if (photoTrigger) {
      photoTrigger.addEventListener("click", openLightbox);
      photoTrigger.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openLightbox();
        }
      });
    }
    if (photoZoomBtn) photoZoomBtn.addEventListener("click", openLightbox);
    if (closeBtn) closeBtn.addEventListener("click", closeLightbox);
    if (zoomInBtn) zoomInBtn.addEventListener("click", () => zoomAroundCenter(scale + 0.5));
    if (zoomOutBtn) zoomOutBtn.addEventListener("click", () => zoomAroundCenter(scale - 0.5));
    if (zoomResetBtn) zoomResetBtn.addEventListener("click", () => zoomAroundCenter(1));

    // Wheel & trackpad pinch zoom centered on pointer
    lightboxStage.addEventListener(
      "wheel",
      (e) => {
        if (!isOpen) return;
        e.preventDefault();
        const factor = e.ctrlKey ? Math.exp(-e.deltaY * 0.01) : Math.exp(-e.deltaY * 0.0025);
        zoomToPoint(scale * factor, e.clientX, e.clientY, true);
      },
      { passive: false }
    );

    // Unified Pointer Events: mouse drag/click-zoom, 1-finger touch pan/swipe-down/double-tap, 2-finger pinch
    lightboxStage.addEventListener("pointerdown", (e) => {
      if (!isOpen) return;
      if (e.pointerType === "mouse" && e.button !== 0) return;
      lightboxStage.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, type: e.pointerType });

      if (pointers.size === 1) {
        hadPinch = false;
        dragStart = {
          x: e.clientX,
          y: e.clientY,
          tx,
          ty,
          moved: false,
          pointerType: e.pointerType,
          target: e.target,
        };
      } else if (pointers.size === 2) {
        hadPinch = true;
        swipeOffsetY = 0;
        const pts = Array.from(pointers.values());
        const dist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y) || 1;
        pinchStart = {
          dist,
          midX: (pts[0].x + pts[1].x) / 2,
          midY: (pts[0].y + pts[1].y) / 2,
          scale,
          tx,
          ty,
        };
        dragStart = null;
      }
    });

    lightboxStage.addEventListener("pointermove", (e) => {
      if (!isOpen || !pointers.has(e.pointerId)) return;
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, type: e.pointerType });

      if (pointers.size === 2 && pinchStart) {
        const pts = Array.from(pointers.values());
        const dist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y) || 1;
        const midX = (pts[0].x + pts[1].x) / 2;
        const midY = (pts[0].y + pts[1].y) / 2;
        const nextScale = clamp(pinchStart.scale * (dist / pinchStart.dist), MIN_SCALE, MAX_SCALE);

        const stageRect = lightboxStage.getBoundingClientRect();
        const cx = stageRect.left + stageRect.width / 2;
        const cy = stageRect.top + stageRect.height / 2;
        const startOx = pinchStart.midX - cx;
        const startOy = pinchStart.midY - cy;
        const ix = (startOx - pinchStart.tx) / pinchStart.scale;
        const iy = (startOy - pinchStart.ty) / pinchStart.scale;
        const curOx = midX - cx;
        const curOy = midY - cy;
        const clamped = clampPan(nextScale, curOx - ix * nextScale, curOy - iy * nextScale);
        scale = nextScale;
        tx = clamped.tx;
        ty = clamped.ty;
        renderTransform(true);
        return;
      }

      if (pointers.size === 1 && dragStart) {
        const dx = e.clientX - dragStart.x;
        const dy = e.clientY - dragStart.y;
        if (Math.hypot(dx, dy) > 6) {
          dragStart.moved = true;
        }
        if (scale > 1.01) {
          lightboxImg.classList.add("is-dragging");
          const clamped = clampPan(scale, dragStart.tx + dx, dragStart.ty + dy);
          tx = clamped.tx;
          ty = clamped.ty;
          renderTransform(true);
        } else if (dragStart.pointerType === "touch" && dy > 0 && Math.abs(dy) > Math.abs(dx)) {
          swipeOffsetY = dy;
          renderTransform(true);
        }
      }
    });

    const handlePointerEnd = (e) => {
      if (!pointers.has(e.pointerId)) return;
      pointers.delete(e.pointerId);
      lightboxImg.classList.remove("is-dragging");

      if (pointers.size < 2) {
        pinchStart = null;
      }

      if (pointers.size === 0) {
        if (swipeOffsetY > 95) {
          closeLightbox();
          return;
        }
        if (swipeOffsetY > 0) {
          swipeOffsetY = 0;
          renderTransform(false);
        }

        if (dragStart && !dragStart.moved && !hadPinch) {
          if (dragStart.target !== lightboxImg) {
            closeLightbox();
          } else if (dragStart.pointerType === "mouse") {
            if (scale > 1.05) {
              zoomAroundCenter(1);
            } else {
              zoomToPoint(CLICK_ZOOM_SCALE, e.clientX, e.clientY, false);
            }
          } else {
            // Double-tap on touch devices toggles 1x <-> 2.5x centered on tap point
            const now = Date.now();
            const nearPrev = Math.hypot(e.clientX - lastTapX, e.clientY - lastTapY) < 36;
            if (now - lastTapTime < 320 && nearPrev) {
              lastTapTime = 0;
              if (scale > 1.05) {
                zoomAroundCenter(1);
              } else {
                zoomToPoint(CLICK_ZOOM_SCALE, e.clientX, e.clientY, false);
              }
            } else {
              lastTapTime = now;
              lastTapX = e.clientX;
              lastTapY = e.clientY;
            }
          }
        }
        dragStart = null;
      }
    };

    lightboxStage.addEventListener("pointerup", handlePointerEnd);
    lightboxStage.addEventListener("pointercancel", handlePointerEnd);

    window.addEventListener("resize", () => {
      if (!isOpen) return;
      const clamped = clampPan(scale, tx, ty);
      tx = clamped.tx;
      ty = clamped.ty;
      renderTransform(true);
    });

    document.addEventListener("keydown", (e) => {
      if (!isOpen) return;
      if (e.key === "Escape") {
        closeLightbox();
      } else if (e.key === "+" || e.key === "=") {
        e.preventDefault();
        zoomAroundCenter(scale + 0.5);
      } else if (e.key === "-") {
        e.preventDefault();
        zoomAroundCenter(scale - 0.5);
      } else if (e.key === "0") {
        e.preventDefault();
        zoomAroundCenter(1);
      }
    });
  }

  // ---------------- Admin Live Theme Swatch Preview ----------------
  const themeSelect = document.getElementById("card-theme");
  const swatchStrip = document.getElementById("theme-swatch-preview");
  if (themeSelect && swatchStrip) {
    const syncThemeSwatches = () => {
      const opt = themeSelect.options[themeSelect.selectedIndex];
      if (!opt) return;
      ["bg", "envelope", "seal", "paper"].forEach((part) => {
        const dot = swatchStrip.querySelector(`[data-swatch="${part}"]`);
        const color = opt.dataset[part];
        if (dot && color) {
          dot.style.background = color;
        }
      });
    };
    themeSelect.addEventListener("change", syncThemeSwatches);
    syncThemeSwatches();
  }

  // ---------------- Admin Live Email Template & Apps Script Updater ----------------
  const emailForm = document.getElementById("email-template-form");
  const emailSubjectInput = document.getElementById("merge-email-subject");
  const emailBodyInput = document.getElementById("merge-email-body");
  const emailErrorEl = document.getElementById("email-template-error");
  const saveEmailBtn = document.getElementById("save-email-template-btn");
  const copyScriptBtn = document.getElementById("copy-apps-script-btn");
  const appsScriptPre = document.getElementById("apps-script-code");

  if (emailForm && emailSubjectInput && emailBodyInput && appsScriptPre) {
    const CONTROL_CHAR_RE = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/;
    const PLACEHOLDER_RE = /\{\{([^{}]*)\}\}/g;
    const ALLOWED_SUBJECT = new Set(["To"]);
    const ALLOWED_BODY = new Set(["To", "Card Link"]);

    const validateEmailFields = (rawSubject, rawBody) => {
      const subject = (rawSubject || "").trim();
      const body = (rawBody || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();

      if (!subject) {
        return { field: "subject", message: "Email subject cannot be empty." };
      }
      if (subject.length > 200) {
        return { field: "subject", message: "Email subject must be 200 characters or fewer." };
      }
      if (/[\r\n]/.test(subject) || CONTROL_CHAR_RE.test(subject)) {
        return { field: "subject", message: "Email subject must be a single line with no control characters." };
      }
      for (const m of subject.matchAll(PLACEHOLDER_RE)) {
        if (!ALLOWED_SUBJECT.has(m[1])) {
          return {
            field: "subject",
            message: `Unknown placeholder {{${m[1]}}} in email subject. Supported placeholder: {{To}}.`,
          };
        }
      }

      if (!body) {
        return { field: "body", message: "Email body cannot be empty." };
      }
      if (body.length > 4000) {
        return { field: "body", message: "Email body must be 4000 characters or fewer." };
      }
      if (CONTROL_CHAR_RE.test(body)) {
        return { field: "body", message: "Email body contains unsupported control characters." };
      }
      if (!body.includes("{{Card Link}}")) {
        return {
          field: "body",
          message: "Email body must include {{Card Link}} so recipients receive their personal card link.",
        };
      }
      for (const m of body.matchAll(PLACEHOLDER_RE)) {
        if (!ALLOWED_BODY.has(m[1])) {
          return {
            field: "body",
            message: `Unknown placeholder {{${m[1]}}} in email body. Supported placeholders are {{To}} and {{Card Link}}.`,
          };
        }
      }
      return { field: null, message: "", subject, body };
    };

    const buildAppsScript = (subject, body) => [
      "function sendCards() {",
      "  // 1) Leave true to preview sample drafts in Gmail; change to false to send.",
      "  const DRY_RUN_CREATE_DRAFTS = true;",
      "  const DRY_RUN_LIMIT = 3; // Sample drafts to create in dry run (0 = all rows)",
      "",
      "  // 2) Email subject and body template (supports {{To}} and {{Card Link}}).",
      `  const EMAIL_SUBJECT = ${JSON.stringify(subject)};`,
      `  const EMAIL_BODY_TEMPLATE = ${JSON.stringify(body)};`,
      "",
      "  const sheet = SpreadsheetApp.getActiveSpreadsheet().getActiveSheet();",
      "  const rows = sheet.getDataRange().getValues();",
      "  const headers = rows[0];",
      "  const idx = (name) => headers.indexOf(name);",
      '  const emailCol = idx("Email");',
      '  const toCol = idx("To");',
      '  const linkCol = idx("Card Link");',
      '  const ccCol = idx("CC");',
      "  if (emailCol === -1 || linkCol === -1) {",
      '    throw new Error("Missing Email or Card Link column. Import the TSV with Tab separator.");',
      "  }",
      '  let sentCol = idx("Email Sent");',
      "  if (sentCol === -1) {",
      "    sentCol = headers.length;",
      '    sheet.getRange(1, sentCol + 1).setValue("Email Sent");',
      "  }",
      "",
      "  let draftedCount = 0;",
      "  for (let i = 1; i < rows.length; i++) {",
      "    const row = rows[i];",
      '    const email = String(row[emailCol] || "").trim();',
      '    const toName = toCol !== -1 ? String(row[toCol] || "Friend").trim() : "Friend";',
      '    const cardLink = String(row[linkCol] || "").trim();',
      '    const cc = ccCol !== -1 ? String(row[ccCol] || "").trim() : "";',
      '    const status = String(row[sentCol] || "").trim();',
      "    if (!email || !cardLink) continue;",
      "",
      '    const subject = EMAIL_SUBJECT.split("{{To}}").join(toName);',
      '    const body = EMAIL_BODY_TEMPLATE.split("{{To}}").join(toName).split("{{Card Link}}").join(cardLink);',
      "    const options = cc ? { cc } : {};",
      "    if (DRY_RUN_CREATE_DRAFTS) {",
      "      if (status) continue; // Already drafted or sent",
      "      GmailApp.createDraft(email, subject, body, options);",
      '      sheet.getRange(i + 1, sentCol + 1).setValue("Drafted");',
      "      draftedCount++;",
      "      if (DRY_RUN_LIMIT > 0 && draftedCount >= DRY_RUN_LIMIT) break;",
      "    } else {",
      '      if (status && status !== "Drafted") continue; // Already sent',
      "      GmailApp.sendEmail(email, subject, body, options);",
      '      sheet.getRange(i + 1, sentCol + 1).setValue("Sent " + new Date().toISOString());',
      "    }",
      "  }",
      "}",
      "",
    ].join("\n");

    const syncEmailTemplate = () => {
      const result = validateEmailFields(emailSubjectInput.value, emailBodyInput.value);
      const isValid = !result.message;

      emailSubjectInput.classList.toggle("is-invalid", result.field === "subject");
      emailBodyInput.classList.toggle("is-invalid", result.field === "body");
      emailSubjectInput.setAttribute("aria-invalid", result.field === "subject" ? "true" : "false");
      emailBodyInput.setAttribute("aria-invalid", result.field === "body" ? "true" : "false");

      if (emailErrorEl) {
        emailErrorEl.textContent = result.message;
        emailErrorEl.classList.toggle("hidden", isValid);
      }
      if (saveEmailBtn) {
        saveEmailBtn.disabled = !isValid;
      }
      if (copyScriptBtn) {
        copyScriptBtn.disabled = !isValid;
      }
      if (isValid) {
        appsScriptPre.textContent = buildAppsScript(result.subject, result.body);
      }
      return isValid;
    };

    emailSubjectInput.addEventListener("input", syncEmailTemplate);
    emailBodyInput.addEventListener("input", syncEmailTemplate);
    emailForm.addEventListener("submit", (e) => {
      if (!syncEmailTemplate()) {
        e.preventDefault();
      }
    });
    syncEmailTemplate();
  }

  // Sortable Read Receipts table in Sender Studio (synced with ?sort=&dir= GET params)
  const receiptTable = document.getElementById("receipt-tracking-table");
  if (receiptTable) {
    const tbody = receiptTable.querySelector("tbody");
    const sortButtons = Array.from(receiptTable.querySelectorAll("thead .table-sort-btn[data-sort-key]"));
    const buttonByKey = new Map(sortButtons.map((btn) => [btn.dataset.sortKey, btn]));
    let activeKey = null;
    let activeDir = "asc";

    const compareRows = (a, b, key, dir) => {
      const mul = dir === "asc" ? 1 : -1;
      const nameA = a.dataset.sortRecipient || "";
      const nameB = b.dataset.sortRecipient || "";
      const emailA = a.dataset.sortEmail || "";
      const emailB = b.dataset.sortEmail || "";
      const nameTie = nameA.localeCompare(nameB, undefined, { sensitivity: "base" }) ||
        emailA.localeCompare(emailB, undefined, { sensitivity: "base" });

      if (key === "recipient") {
        return nameTie * mul;
      }

      if (key === "opened" || key === "video") {
        const countAttr = key === "opened" ? "sortOpenedCount" : "sortVideoCount";
        const atAttr = key === "opened" ? "sortOpenedAt" : "sortVideoAt";
        const countA = parseInt(a.dataset[countAttr] || "0", 10) || 0;
        const countB = parseInt(b.dataset[countAttr] || "0", 10) || 0;
        const hasA = countA > 0 ? 1 : 0;
        const hasB = countB > 0 ? 1 : 0;
        if (hasA !== hasB) return (hasA - hasB) * mul;

        const atA = a.dataset[atAttr] || "";
        const atB = b.dataset[atAttr] || "";
        if (atA !== atB) return atA.localeCompare(atB) * mul;

        if (countA !== countB) return (countA - countB) * mul;
        return nameTie;
      }
      return nameTie * mul;
    };

    const syncSortUrlAndForms = (key, dir) => {
      try {
        const url = new URL(window.location.href);
        url.searchParams.set("sort", key);
        url.searchParams.set("dir", dir);
        window.history.replaceState(null, "", url.toString());
      } catch {
        // Ignore history errors in restricted environments
      }
      receiptTable.dataset.sortKey = key;
      receiptTable.dataset.sortDir = dir;
      receiptTable.querySelectorAll('input[name="sort"]').forEach((el) => {
        el.value = key;
      });
      receiptTable.querySelectorAll('input[name="dir"]').forEach((el) => {
        el.value = dir;
      });
    };

    const applySort = (key, dir, updateUrl = true) => {
      const btn = buttonByKey.get(key);
      if (!tbody || !btn) return;
      const rows = Array.from(tbody.querySelectorAll("tr[data-sort-recipient]"));
      if (rows.length === 0) return;

      activeKey = key;
      activeDir = dir === "desc" ? "desc" : "asc";

      if (rows.length >= 2) {
        rows.sort((a, b) => compareRows(a, b, activeKey, activeDir));
        rows.forEach((row) => tbody.appendChild(row));
      }

      sortButtons.forEach((otherBtn) => {
        const th = otherBtn.closest("th");
        if (!th) return;
        if (otherBtn === btn) {
          th.setAttribute("aria-sort", activeDir === "asc" ? "ascending" : "descending");
        } else {
          th.setAttribute("aria-sort", "none");
        }
      });

      if (updateUrl) {
        syncSortUrlAndForms(activeKey, activeDir);
      }
    };

    // Initialize from URL GET params (or server-rendered data attributes)
    const params = new URLSearchParams(window.location.search);
    const initialKey = (params.get("sort") || receiptTable.dataset.sortKey || "").trim().toLowerCase();
    if (buttonByKey.has(initialKey)) {
      const initialBtn = buttonByKey.get(initialKey);
      const rawDir = (params.get("dir") || receiptTable.dataset.sortDir || "").trim().toLowerCase();
      const initialDir = rawDir === "asc" || rawDir === "desc" ? rawDir : (initialBtn.dataset.defaultDir || "asc");
      applySort(initialKey, initialDir, false);
    }

    sortButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.sortKey;
        const defaultDir = btn.dataset.defaultDir || "asc";
        const nextDir = activeKey === key ? (activeDir === "asc" ? "desc" : "asc") : defaultDir;
        applySort(key, nextDir, true);
      });
    });
  }

  // Convert server-rendered UTC timestamps into the browser's local time zone
  const dateFmt = new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "2-digit",
    year: "numeric",
  });
  const timeFmt = new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    timeZoneName: "short",
  });

  const formatLocalTimestamps = (root = document) => {
    if (!root || typeof root.querySelectorAll !== "function") return;
    const nodes = root.matches && root.matches("[data-utc-ts]")
      ? [root]
      : Array.from(root.querySelectorAll("[data-utc-ts]"));
    nodes.forEach((el) => {
      const raw = (el.getAttribute("data-utc-ts") || "").trim();
      if (!raw) return;
      const dt = new Date(raw);
      if (Number.isNaN(dt.getTime())) return;
      el.textContent = `${dateFmt.format(dt)} \u00b7 ${timeFmt.format(dt)}`;
    });
  };

  formatLocalTimestamps(document);
  document.addEventListener("htmx:afterSwap", (e) => {
    formatLocalTimestamps(e.detail && e.detail.target ? e.detail.target : document);
  });
})();





