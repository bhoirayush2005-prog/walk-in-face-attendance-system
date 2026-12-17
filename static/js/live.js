/*
 * Live attendance:
 * Posts frames continuously (~120 ms) while never blocking the next walker.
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
 *   late_count,
 *   liveness: 'walkby' | 'blink',
 *   marked_people: [...]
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

  let cam, busy = false, bannerHoldUntil = 0, fails = 0, timer = null;

  // Update the status panel and optional status tag.
  const set = (cls, title, desc, tag, tagCls) => {
    root.className = 'lw ' + cls;
    vs.textContent = title;
    vd.textContent = desc;
    mt.classList.toggle('hide', !tag);
    mt.classList.toggle('er', tagCls === 'er');
    ml.textContent = tag || '';
  };

  // Map each server response status to its display behavior.
  const STATES = {
    no_face: r => {
      if (Date.now() < bannerHoldUntil) return;
      set('', 'Waiting for a face…', 'Walk past and glance briefly at the camera.');
    },

    waiting_for_blink: r => set(
      'vs-info',
      'Blink to verify…',
      'Face detected. Blink once so we know you are a real person.',
      'Scanning…'
    ),

    unknown: r => {
      if (Date.now() < bannerHoldUntil) return;
      set('vs-er', 'Face not recognised.', 'Please see the administrator.', 'Unknown', 'er');
      bannerHoldUntil = Date.now() + 1400;
    },

    already_marked: r => {
      if (Date.now() < bannerHoldUntil) return;
      set('vs-info', 'Already marked today.', `${r.name} · ${r.time || ''}`, r.name);
      bannerHoldUntil = Date.now() + 1500;
    },

    marked: r => {
      const people = Array.isArray(r.marked_people) && r.marked_people.length
        ? r.marked_people
        : [r];
      const title = r.liveness === 'walkby'
        ? 'Attendance marked.'
        : 'Blink verified. Attendance marked.';
      const namesTag = people.length > 1
        ? `${people.length} marked`
        : `${r.name} · ${r.match}% match`;

      set(
        'vs-ok',
        title,
        people.map(p => `${p.name} (${p.roll_no}) · ${p.time}`).join(' | '),
        namesTag
      );
      bannerHoldUntil = Date.now() + 2200;
      people.forEach(add);
    }
  };

  // Add a newly marked person to the recent attendance list.
  function add(r) {
    empty?.remove();

    const d = document.createElement('div');
    d.className = 'lc';

    const ini = (r.name || '')
      .trim()
      .split(/\s+/)
      .filter(Boolean)
      .map(w => w[0])
      .join('')
      .slice(0, 2)
      .toUpperCase();
    d.innerHTML = `<div class="ini"></div><div><b style="font-weight:500"></b><small></small></div>`;

    d.querySelector('.ini').textContent = ini;
    d.querySelector('b').textContent = r.name;
    d.querySelector('small').textContent =
      `${r.time} · ${r.attendance === 'late' ? 'Late' : 'Present'}`;

    list.prepend(d);
    while (list.children.length > 8) list.lastChild.remove();

    if (r.present_count != null) {
      cnt.textContent = `${r.present_count} present today · ${r.late_count} late arrivals`;
    }
  }

  // Capture a frame and submit it continuously so <1s walk-bys are never missed.
  async function tick() {
    if (busy || !cam) return;

    const frame = cam.snap(640, 480, .7);
    if (!frame) return;

    busy = true;

    try {
      const r = await FT.post(root.dataset.url, { frame, client_id: clientId });
      fails = 0;
      (STATES[r.status] || STATES.no_face)(r);
    } catch (e) {
      if (e.message === 'auth') {
        clearInterval(timer);
        timer = null;
      } else if (++fails >= 3) {
        set('vs-er', 'Connection problem', 'Cannot reach the server. Retrying…');
      }
    }

    busy = false;
  }

  // Initialize the camera and begin fast frame polling (~8 FPS max, gated by busy).
  FT.camera(box).then(c => {
    cam = c;

    if (!c) {
      set('vs-er', 'Camera unavailable', 'Fix the camera issue shown above, then reload.');
    } else {
      timer = setInterval(tick, 120);
    }
  });

  // Stop the camera and polling timer when the page is left.
  addEventListener('pagehide', () => {
    clearInterval(timer);
    timer = null;
    cam?.stop();
  });
})();