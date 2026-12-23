// Runs before first paint so the saved theme never flashes.
try {
  const saved = localStorage.getItem('theme');
  if (saved) document.documentElement.dataset.theme = saved;
} catch { /* storage blocked: follow the system theme */ }
