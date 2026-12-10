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

  