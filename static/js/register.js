/*
 * Register New Person
 * Flow: enter details -> capture face -> show success.
 * Backend contract: see README.md.
 */
(() => {
  // Collect the registration form and multi-step UI elements.
  const form = document.getElementById('reg-form'),
    cap = document.querySelector('.capture'),
    steps = [...document.querySelectorAll('[data-step]')],
    ind = [...document.querySelectorAll('.steps div')],
    requiredSamples = JSON.parse(cap.dataset.poses || '[]').length || 5;

  // Show only the selected registration step and update progress indicators.
  const show = n => {
    steps.forEach(s =>
      s.classList.toggle('hide', +s.dataset.step !== n)
    );

    ind.forEach((d, i) =>
      d.classList.toggle('on', i + 1 === n)
    );

    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  // Display validation errors returned by local or server-side validation.
  const err = (m = {}) => {
    form.querySelectorAll('[data-err]').forEach(e => {
      const t = m[e.dataset.err];

      e.textContent = t || '';
      e.classList.toggle('hide', !t);
      form.elements[e.dataset.err]?.classList.toggle('bad', !!t);
    });
  };

  // Validate entered details before starting face capture.
  form.addEventListener('submit', e => {
    e.preventDefault();

    const f = Object.fromEntries(new FormData(form)),
      m = {};

    if (!f.name?.trim())
      m.name = 'Enter the student’s full name.';

    if (!f.roll_no?.trim())
      m.roll_no = 'Enter a roll number.';

    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test((f.email || '').trim()))
      m.email = 'Enter a valid email address.';

    if (!f.division?.trim())
      m.division = 'Select a division.';

    if (f.password.length < 6)
      m.password = 'Use at least 6 characters.';

    if (!f.confirm_password)
      m.confirm_password = 'Please confirm the password.';
    else if (f.password !== f.confirm_password)
      m.confirm_password = 'Passwords do not match.';

    err(m);
    if (Object.keys(m).length)
      return;

    show(2);
    cap.ftReset();
    cap.ftStart();
  });

  // Enable registration only after the required face captures are complete.
  const reg = document.getElementById('reg-submit');

  cap.addEventListener('capture:change', e =>
    reg.disabled = e.detail.count < e.detail.total
  );

  // Return to the details step and stop the capture process.
  document.getElementById('reg-back').onclick = () => {
    cap.ftStop();
    show(1);
  };

  // Submit the details and face encodings to the backend.
  reg.onclick = async () => {
    reg.disabled = true;
    reg.textContent = 'Registering…';

    const f = Object.fromEntries(new FormData(form));
    f.encodings = cap.ftEncodings();

    try {
      const r = await FT.post(form.dataset.url, f);

      if (r.status === 'ok') {
        cap.ftStop();
        const u = r.user;

        document.querySelector('[data-s=name]').textContent = u.name;
        document.querySelectorAll('[data-s=name2]').forEach(x =>
          x.textContent = u.name
        );

        document.querySelector('[data-s=roll]').textContent = u.roll_no;
        document.querySelector('[data-s=div]').textContent = u.division;
        document.querySelector('[data-s=email]').textContent = u.email;
        document.querySelector('[data-s=ini]').textContent = (u.name || '')
          .trim()
          .split(/\s+/)
          .filter(Boolean)
          .map(w => w[0])
          .join('')
          .slice(0, 2)
          .toUpperCase();

        show(3);
      } else {
        cap.ftStop();
        show(1);
        err(r.errors || {});
        FT.toast(r.message || 'Please fix the highlighted fields.');
      }
    } catch (x) {
      if (x.message !== 'auth')
        FT.toast('Could not reach the server. Nothing was saved.');
    }

    reg.textContent = 'Register';
    reg.disabled = cap.ftEncodings().length < requiredSamples;
  };

  // Reset the form and capture state to begin another registration.
  document.getElementById('reg-again')?.addEventListener('click', () => {
    form.reset();
    err();
    cap.ftReset();
    show(1);
  });

  // Start the flow with the details step.
  show(1);
})();