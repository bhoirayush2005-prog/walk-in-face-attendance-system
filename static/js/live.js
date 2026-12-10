/*
 * Live attendance:
 * Posts a frame to data-url every 600 ms and renders the result.
 *
 * Response:
 * {
 *   status: 'no_face' | 'waiting_for_blink' | 'unknown' |
 *           'already_marked' | 'marked',
 *   name,
 *   roll_no,
 *   division,
 *   time,
 *   match,
 *   attendance: 'present' | 'late',
 *   present_count,
 *   late_count
 * }
 */
(() => {
  // Locate and cache the live attendance page elements.
  const root = document.getElementById('live');
  if (!root) return;

  const box = root.querySelector('[data-cam]');
  const vs = root.querySelector('#vs');
  const vd = root.querySelector('#vd');
  const mt = root.querySelector('#mt');
  const ml = root.querySelector('#ml');
  const list = root.querySelector('#chk');
  const cnt = root.querySelector('#cnt');
  const empty = root.querySelector('#chk-empty');

  // Generate a unique identifier for this live attendance session.
  const clientId = crypto.randomUUID ? crypto.randomUUID() : String(Date.now());

  let cam, busy = false, hold = 0, fails = 0;

  // Update the status panel and optional status tag.
  const set = (cls, title, desc, tag, tagCls) => {
    root.className = 'lw ' + cls;
    vs.textContent = title;
    vd.textContent = desc;
    mt.classList.toggle('hide', !tag);
    mt.classList.toggle('er', tagCls === 'er');
    ml.textContent = tag || '';
  };
