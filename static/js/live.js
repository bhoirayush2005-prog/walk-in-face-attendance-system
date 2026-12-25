/*
 * Polls /attendance/live-status for updates from the backend 7-stage pipeline.
 * No browser webcam or base64 upload is needed.
 */
(() => {
  const root = document.getElementById('live');
  if (!root) return;

  const vs = root.querySelector('#vs');
  const vd = root.querySelector('#vd');
  const mt = root.querySelector('#mt');
  const ml = root.querySelector('#ml');
  const camDot = root.querySelector('#cam-dot');
  const camBadgeText = root.querySelector('#cam-badge-text');
  const list = root.querySelector('#chk');
  const cnt = root.querySelector('#cnt');
  const empty = root.querySelector('#chk-empty');

  const statusUrl = root.dataset.statusUrl;

  function renderCheckins(events) {
    if (!Array.isArray(events) || !events.length) return;
    empty?.remove();
    list.innerHTML = '';
    events.slice(0, 8).forEach(r => {
      const d = document.createElement('div');
      d.className = 'lc';
      const ini = (r.name || '').trim().split(/\s+/).filter(Boolean).map(w => w[0]).join('').slice(0, 2).toUpperCase();
      d.innerHTML = `<div class="ini"></div><div><b style="font-weight:500"></b><small></small></div>`;
      d.querySelector('.ini').textContent = ini;
      d.querySelector('b').textContent = r.name;
      d.querySelector('small').textContent = `${r.time} · ${r.attendance === 'late' ? 'Late' : 'Present'}`;
      list.appendChild(d);
    });
  }

  async function poll() {
    try {
      const res = await fetch(statusUrl, { credentials: 'same-origin' });
      if (!res.ok) return;
      const r = await res.json();

      if (r.present_count != null) {
        cnt.textContent = `${r.present_count} present today · ${r.late_count} late arrivals`;
      }
      renderCheckins(r.recent_events);

      if (!r.running) {
        if (camDot) camDot.style.background = '#ef4444';
        if (camBadgeText) camBadgeText.textContent = 'USB Camera stopped';
        root.className = 'lw vs-er';
        vs.textContent = 'Live session is not running';
        vd.textContent = r.message || 'End this session and start a new one.';
        mt.classList.add('hide');
      } else if (r.status === 'error') {
        if (camDot) camDot.style.background = '#ef4444';
        if (camBadgeText) camBadgeText.textContent = 'Pipeline error';
        root.className = 'lw vs-er';
        vs.textContent = 'Pipeline error';
        vd.textContent = r.message || 'Check server logs for details.';
        mt.classList.add('hide');
      } else if (!r.camera_connected) {
        if (camDot) camDot.style.background = '#ef4444';
        if (camBadgeText) camBadgeText.textContent = 'USB Camera disconnected';
        root.className = 'lw vs-er';
        vs.textContent = 'USB camera disconnected';
        vd.textContent = 'Check ADB/scrcpy/DroidCam connection.';
        mt.classList.add('hide');
      } else {
        if (camDot) camDot.style.background = '#22c55e';
        if (camBadgeText) camBadgeText.textContent = 'USB Camera active';
        if (r.status === 'marked') {
          root.className = 'lw vs-ok';
          vs.textContent = 'Attendance marked.';
          vd.textContent = `${r.name} (${r.roll_no})`;
          mt.classList.remove('hide', 'er');
          ml.textContent = `${r.name} · ${r.match}% match`;
        } else if (r.status === 'already_marked') {
          root.className = 'lw vs-info';
          vs.textContent = 'Already marked (cooldown active).';
          vd.textContent = r.name || '';
          mt.classList.remove('hide', 'er');
          ml.textContent = r.name || '';
        } else {
          root.className = 'lw';
          vs.textContent = 'Waiting for a face…';
          vd.textContent = 'Walk past the camera naturally (no blinking needed).';
          mt.classList.add('hide');
        }
      }
    } catch (_) {
      // Ignore transient network drops
    }
  }

  const timer = setInterval(poll, 400);
  poll();
  addEventListener('pagehide', () => clearInterval(timer));
})();