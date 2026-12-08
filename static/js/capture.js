/*
 * 5-pose face capture component.
 *
 * Markup:
 *   macros.capture_panel()
 *
 * Request:
 *   Each capture POSTs { image, pose } to data-capture-url.
 *
 * Response:
 *   {
 *     status: 'ok' | 'no_face' | 'multiple_faces' | 'error',
 *     encoding: [128 numbers]
 *   }
 *
 * Public API on the root element:
 *   ftStart()
 *   ftStop()
 *   ftReset()
 *   ftEncodings()
 *
 * Events:
 *   Emits 'capture:change' whenever the capture state is painted.
 */

// Initialize every face-capture component on the page.
document.querySelectorAll('.capture').forEach(root => {

  // Read component configuration and create DOM query helpers.
  const poses = JSON.parse(root.dataset.poses);
  const url = root.dataset.captureUrl;
  const q = s => root.querySelector(s);
  const qa = s => root.querySelectorAll(s);

  // Store captured encodings, thumbnails, camera state, and busy state.
  let enc = [];
  let thumbs = [];
  let cam = null;
  let busy = false;

  // Messages returned for failed or invalid face captures.
  const MSG = {
    no_face: 'No face detected. Move closer and face the camera.',
    multiple_faces: 'More than one face in view. Only the student should be in frame.',
    error: 'Capture failed. Please try again.',
  };

  // Update the capture progress, thumbnails, buttons, and summary.
  function paint() {
    const n = enc.length;
    const done = n >= poses.length;

    // Update progress count, percentage, and progress bar.
    q('[data-count]').textContent = n;
    q('[data-pct]').textContent = Math.round(n / poses.length * 100) + '%';
    q('[data-bar]').style.width = n / poses.length * 100 + '%';

    // Render captured thumbnails or empty camera placeholders.
    qa('[data-thumb]').forEach((t, i) => {
      t.className = thumbs[i] ? 'ok' : '';
      t.innerHTML = thumbs[i]
        ? `<img alt="Sample ${i + 1}" src="${thumbs[i]}">`
        : FT.icons.cam;
    });

    // Mark poses that have already been captured.
    qa('[data-pose]').forEach((p, i) => p.classList.toggle('d', i < n));

    // Update the capture button for busy, complete, and active states.
    const b = q('[data-cap]');
    b.disabled = done || busy || !cam;
    b.querySelector('span').textContent =
      busy
        ? 'Checking…'
        : done
        ? 'All samples captured'
        : 'Capture: ' + poses[n];

    // Update retake, hint, and summary elements.
    q('[data-retake]').disabled = !n || busy;
    q('[data-hint]').textContent =
      done
        ? 'All samples captured'
        : 'Keep your face inside the guide';
    q('[data-summary]').textContent =
      done
        ? `${n} of ${poses.length} samples ready. You can now continue.`
        : `Capture all ${poses.length} poses to continue.`;

    // Notify listeners that the capture state has changed.
    root.dispatchEvent(
      new CustomEvent('capture:change', {
        bubbles: true,
        detail: {
          count: n,
          total: poses.length,
          encodings: enc,
        },
      })
    );
  }

  