/*
 * Shared FaceTrack frontend utilities and declarative UI behaviors.
 *
 * Exports window.FT:
 *   FT.icons.cam      SVG markup for camera placeholder
 *   FT.toast(msg, ms) Show transient status toast
 *   FT.post(url, obj) POST JSON with CSRF header and auth handling
 *   FT.camera(box)    Start webcam stream inside a .cam container
 */
(() => {
  const FT = {
    icons: {
      cam: '<svg class="i" aria-hidden="true" viewBox="0 0 24 24"><path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/></svg>',
    },

    toast(msg, ms = 3200) {
      document.querySelector('.toast')?.remove();
      const el = document.createElement('div');
      el.className = 'toast';
      el.setAttribute('role', 'status');
      el.setAttribute('aria-live', 'polite');
      el.textContent = msg;
      document.body.appendChild(el);
      clearTimeout(FT._toastTimer);
      FT._toastTimer = setTimeout(() => el.remove(), ms);
    },

    async post(url, data) {
      const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
      const headers = { 'Content-Type': 'application/json' };
      if (csrf) headers['X-CSRFToken'] = csrf;

      const res = await fetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers,
        body: JSON.stringify(data),
      });

      if (res.status === 401 || res.status === 403 || (res.redirected && res.url.includes('/login'))) {
        FT.toast('Session expired. Please sign in again.');
        setTimeout(() => { location.href = '/login'; }, 800);
        throw new Error('auth');
      }

      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }

      return res.json();
    },

    async camera(box) {
      if (!box) return null;
      const msgEl = box.querySelector('.nocam');
      const badge = box.querySelector('.badge');

      const showError = text => {
        box.classList.add('nocamera');
        badge?.classList.add('hide');
        if (msgEl) {
          msgEl.classList.remove('hide');
          msgEl.textContent = text;
        }
      };

      if (!navigator.mediaDevices?.getUserMedia) {
        showError('Camera unavailable in this browser or requires HTTPS.');
        return null;
      }

      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' },
          audio: false,
        });
      } catch (err) {
        const name = err?.name || '';
        if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
          showError('Camera permission denied. Allow camera access in your browser and reload.');
        } else if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
          showError('No camera detected. Connect a webcam and reload.');
        } else if (name === 'NotReadableError' || name === 'TrackStartError') {
          showError('Camera is in use by another app. Close it and reload.');
        } else {
          showError('Could not start camera. Check browser permissions and reload.');
        }
        return null;
      }

      box.querySelector('video')?.remove();
      box.classList.remove('nocamera');
      badge?.classList.remove('hide');
      msgEl?.classList.add('hide');

      const video = document.createElement('video');
      video.autoplay = true;
      video.muted = true;
      video.playsInline = true;
      video.srcObject = stream;
      box.prepend(video);

      await new Promise(resolve => {
        if (video.readyState >= 2) return resolve();
        video.addEventListener('loadeddata', resolve, { once: true });
        setTimeout(resolve, 1500);
      });
      video.play().catch(() => {});

      const canvas = document.createElement('canvas');
      const ctx = canvas.getContext('2d');

      return {
        snap(w = 640, h = 480, quality = 0.85) {
          if (!stream || video.readyState < 2 || !video.videoWidth) return null;
          canvas.width = w;
          canvas.height = h;

          // Center-crop source video to match target aspect ratio without stretching.
          const vw = video.videoWidth;
          const vh = video.videoHeight;
          const targetRatio = w / h;
          const srcRatio = vw / vh;
          let sx = 0, sy = 0, sw = vw, sh = vh;
          if (srcRatio > targetRatio) {
            sw = vh * targetRatio;
            sx = (vw - sw) / 2;
          } else if (srcRatio < targetRatio) {
            sh = vw / targetRatio;
            sy = (vh - sh) / 2;
          }

          ctx.drawImage(video, sx, sy, sw, sh, 0, 0, w, h);
          return canvas.toDataURL('image/jpeg', quality);
        },

        stop() {
          stream?.getTracks().forEach(t => t.stop());
          stream = null;
          video.remove();
          badge?.classList.add('hide');
          if (msgEl) {
            msgEl.classList.remove('hide');
            msgEl.textContent = 'Starting camera…';
          }
        },
      };
    },
  };

  window.FT = FT;

  // Show/hide password toggle buttons.
  document.addEventListener('click', e => {
    const toggle = e.target.closest('[data-toggle-pw]');
    if (toggle) {
      const inp = document.querySelector(toggle.dataset.togglePw);
      if (!inp) return;
      const show = inp.type === 'password';
      inp.type = show ? 'text' : 'password';
      toggle.setAttribute('aria-pressed', String(show));
      return;
    }

    // Open native <dialog> modals.
    const opener = e.target.closest('[data-open-dialog]');
    if (opener) {
      document.querySelector(opener.dataset.openDialog)?.showModal?.();
      return;
    }

    // Close native <dialog> modals via button or backdrop click.
    const closer = e.target.closest('[data-close-dialog]');
    if (closer) {
      closer.closest('dialog')?.close?.();
      return;
    }

    if (e.target instanceof HTMLDialogElement) {
      e.target.close();
    }
  });

  // Auto-submit selects/inputs marked with data-autosubmit.
  document.addEventListener('change', e => {
    const el = e.target.closest('[data-autosubmit]');
    if (el?.form) el.form.submit();
  });

  // Show loading label on form submission and restore on bfcache navigation.
  document.addEventListener('submit', e => {
    const btn = e.submitter?.matches?.('[data-loading]')
      ? e.submitter
      : e.target.querySelector('[data-loading]');
    if (!btn) return;
    if (!btn.dataset.origText) btn.dataset.origText = btn.textContent;
    btn.textContent = btn.dataset.loading;
    setTimeout(() => { btn.disabled = true; }, 0);
  });

  addEventListener('pageshow', () => {
    document.querySelectorAll('[data-loading]').forEach(btn => {
      if (btn.dataset.origText) btn.textContent = btn.dataset.origText;
      btn.disabled = false;
    });
  });

  // Auto-dismiss success flash messages.
  document.querySelectorAll('[data-autohide]').forEach(el => {
    setTimeout(() => {
      el.style.transition = 'opacity .3s';
      el.style.opacity = '0';
      setTimeout(() => el.remove(), 300);
    }, 4000);
  });
})();
