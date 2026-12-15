(function () {
  const body = document.body;
  document.querySelectorAll('[data-sidebar-toggle]').forEach((btn) => {
    btn.addEventListener('click', () => body.classList.toggle('sidebar-open'));
  });
  document.querySelectorAll('[data-sidebar-close]').forEach((el) => {
    el.addEventListener('click', () => body.classList.remove('sidebar-open'));
  });

  document.querySelectorAll('[data-counter]').forEach((el) => {
    const target = parseFloat(el.dataset.counter.replace(/[^\d.]/g, '')) || 0;
    const duration = 900;
    const start = performance.now();
    const decimals = el.dataset.counter.includes('.') ? 1 : 0;
    const fmt = new Intl.NumberFormat('ru-RU', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
    function step(now) {
      const progress = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const val = Math.floor(target * eased * Math.pow(10, decimals)) / Math.pow(10, decimals);
      el.textContent = fmt.format(val);
      if (progress < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  });

  document.querySelectorAll('.dropzone').forEach((dz) => {
    const input = dz.querySelector('input[type=file]');
    if (!input) return;
    dz.addEventListener('click', () => input.click());
    ['dragenter', 'dragover'].forEach((ev) =>
      dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add('dragover'); })
    );
    ['dragleave', 'drop'].forEach((ev) =>
      dz.addEventListener(ev, () => dz.classList.remove('dragover'))
    );
    dz.addEventListener('drop', (e) => {
      e.preventDefault();
      if (e.dataTransfer.files.length) {
        input.files = e.dataTransfer.files;
        const label = dz.querySelector('.dz-filename');
        if (label) label.textContent = e.dataTransfer.files[0].name;
      }
    });
    input.addEventListener('change', () => {
      const label = dz.querySelector('.dz-filename');
      if (label && input.files.length) label.textContent = input.files[0].name;
    });
  });
})();