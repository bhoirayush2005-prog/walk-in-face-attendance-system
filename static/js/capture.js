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
  let starting = false;

  // Messages returned for failed or invalid face captures.
  const MSG = {
    no_face: 'No face detected. Move closer and face the camera.',
    multiple_faces: 'More than one face in view. Only the student should be in frame.',
    blurry: 'Image is too blurry. Hold steady and ensure good lighting.',
    bad_pose: 'Head angle is too extreme. Look closer to the camera.',
    spoof: 'Live face check failed. Use a real face (no photo or screen).',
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

  // Capture the current camera frame and send it to the server.
  q('[data-cap]').onclick = async () => {
    if (!cam || busy) return;

    // Capture a full-size image and a smaller preview thumbnail.
    const img = cam.snap(640, 480);
    const th = cam.snap(144, 168, .7);

    if (!img) {
      FT.toast('Camera is still starting. Try again in a second.');
      return;
    }

    busy = true;
    paint();

    try {
      // Send the image and next pose to the configured capture endpoint.
      const r = await FT.post(url, {
        image: img,
        pose: poses[enc.length],
      });

      if (r.status === 'ok') {
        enc.push(r.encoding);
        thumbs.push(th);
      } else {
        FT.toast(r.message || MSG[r.status] || MSG.error);
      }
    } catch (e) {
      if (e.message !== 'auth') {
        FT.toast(
          'Could not reach the server. Check your connection and retry.'
        );
      }
    }

    busy = false;
    paint();
  };

  // Remove the latest captured pose and thumbnail.
  q('[data-retake]').onclick = () => {
    enc.pop();
    thumbs.pop();
    paint();
  };

  // Start or reuse the component's camera.
  root.ftStart = async () => {
    if (cam || starting) return;
    starting = true;
    try {
      cam = await FT.camera(q('[data-cam]'));
    } finally {
      starting = false;
      paint();
    }
  };

  // Stop the camera and clear the local camera reference.
  root.ftStop = () => {
    cam?.stop();
    cam = null;
    paint();
  };

  // Clear all captured encodings and thumbnails.
  root.ftReset = () => {
    enc = [];
    thumbs = [];
    paint();
  };

  // Return the collected face encodings.
  root.ftEncodings = () => enc;

  // Initialize the component UI.
  paint();

  // Stop the camera when the page is leaving.
  addEventListener('pagehide', () => cam?.stop());
});