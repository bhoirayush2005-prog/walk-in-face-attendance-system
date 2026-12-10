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
    ind = [...document.querySelectorAll('.steps div')];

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

    if (f.password.length < 6)
      m.password = 'Use at least 6 characters.';

    if (f.password !== f.confirm_password)
      m.confirm_password = 'Passwords do not match.';

    err(m);
    if (Object.keys(m).length)
      return;

    show(2);
    cap.ftReset();
    cap.ftStart();
  });

  