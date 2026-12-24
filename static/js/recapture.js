/*
 * Admin user detail page: re-capture 5 face poses and save new encodings.
 */
(() => {
  const box = document.getElementById('rc-box');
  if (!box) return;

  const cap = box.querySelector('.capture');
  const save = document.getElementById('rc-save');
  const start = document.getElementById('rc-start');
  const cancel = document.getElementById('rc-cancel');

  start.onclick = () => {
    box.classList.remove('hide');
    start.classList.add('hide');
    cap.ftReset();
    cap.ftStart();
  };

  cancel.onclick = () => {
    cap.ftStop();
    box.classList.add('hide');
    start.classList.remove('hide');
  };

  cap.addEventListener('capture:change', e => {
    save.disabled = e.detail.count < e.detail.total;
  });

  save.onclick = async () => {
    save.disabled = true;
    save.textContent = 'Saving…';
    try {
      const r = await FT.post(box.dataset.saveUrl, {
        user_id: +box.dataset.user,
        encodings: cap.ftEncodings(),
      });
      if (r.status === 'ok') {
        FT.toast('Face data updated.');
        setTimeout(() => location.reload(), 900);
      } else {
        FT.toast(r.message || 'Could not save face data.');
        save.disabled = false;
      }
    } catch (e) {
      if (e.message !== 'auth') {
        FT.toast('Could not reach the server. Nothing was saved.');
      }
      save.disabled = false;
    }
    save.textContent = 'Save new face data';
  };
})();
