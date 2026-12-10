/*
 * 5-pose face capture component.
 *
 * Markup:
 * - Rendered from macros.capture_panel().
 *
 * Capture request:
 * - Each capture sends { image, pose } to data-capture-url.
 * - The response contains a status and, on success, a 128-number encoding.
 *
 * Root element API:
 * - ftStart(), ftStop(), ftReset(), and ftEncodings().
 * - Emits the 'capture:change' custom event after state updates.
 */

document.querySelectorAll('.capture').forEach(root => {

  // Component configuration and DOM helpers.
  const poses = JSON.parse(root.dataset.poses);
  const url = root.dataset.captureUrl;
  const q = selector => root.querySelector(selector);
  const qa = selector => root.querySelectorAll(selector);

  // Capture state.
  let enc = [];
  let thumbs = [];
  let cam = null;
  let busy = false;

  // User-facing messages for capture API responses.
  const MSG = {
    no_face: 'No face detected. Move closer and face the camera.',
    multiple_faces: 'More than one face in view. Only the student should be in frame.',
    error: 'Capture failed. Please try again.'
  };

  // Update the progress UI and notify listeners of the latest state.
  function paint() {
    const n = enc.length;
    const done = n >= poses.length;

    q('[data-count]').textContent = n;
    q('[data-pct]').textContent = Math.round(n / poses.length * 100) + '%';
    q('[data-bar]').style.width = n / poses.length * 100 + '%';

    qa('[data-thumb]').forEach((t, i) => {
      t.className = thumbs[i] ? 'ok' : '';
      t.innerHTML = thumbs[i]
        ? `<img alt="Sample ${i + 1}" src="${thumbs[i]}">`
        : FT.icons.cam;
    });

    qa('[data-pose]').forEach((p, i) => p.classList.toggle('d', i < n));

    const b = q('[data-cap]');
    b.disabled = done || busy || !cam;
    b.querySelector('span').textContent = busy
      ? 'Checking…'
      : done
        ? 'All samples captured'
        : 'Capture: ' + poses[n];

    q('[data-retake]').disabled = !n || busy;
    q('[data-hint]').textContent = done
      ? 'All samples captured'
      : 'Keep your face inside the guide';
    q('[data-summary]').textContent = done
      ? `${n} of ${poses.length} samples ready. You can now continue.`
      : `Capture all ${poses.length} poses to continue.`;

    root.dispatchEvent(new CustomEvent('capture:change', {
      bubbles: true,
      detail: {
        count: n,
        total: poses.length,
        encodings: enc
      }
    }));
  }

  // Capture the current frame and submit it for face encoding.
  q('[data-cap]').onclick = async () => {
    if (!cam || busy) return;

    const img = cam.snap(640, 480);
    const th = cam.snap(144, 168, .7);

    if (!img) {
      FT.toast('Camera is still starting. Try again in a second.');
      return;
    }

    busy = true;
    paint();

    try {
      const r = await FT.post(url, {
        image: img,
        pose: poses[enc.length]
      });

      if (r.status === 'ok') {
        enc.push(r.encoding);
        thumbs.push(th);
      } else {
        FT.toast(MSG[r.status] || MSG.error);
      }
    } catch (e) {
      if (e.message !== 'auth') {
        FT.toast('Could not reach the server. Check your connection and retry.');
      }
    }

    busy = false;
    paint();
  };

  // Remove the most recently captured pose.
  q('[data-retake]').onclick = () => {
    enc.pop();
    thumbs.pop();
    paint();
  };

  // Public root-element controls for camera and capture state.
  root.ftStart = async () => {
    if (cam) return;
    cam = await FT.camera(q('[data-cam]'));
    paint();
  };

  root.ftStop = () => {
    cam?.stop();
    cam = null;
    paint();
  };

  root.ftReset = () => {
    enc = [];
    thumbs = [];
    paint();
  };

  root.ftEncodings = () => enc;

  // Initialize the UI and stop the camera when leaving the page.
  paint();
  addEventListener('pagehide', () => cam?.stop());
});