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

  