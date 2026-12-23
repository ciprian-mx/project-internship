// The look that you chose in the settings, set before the page is drawn. Without a choice it follows your system.
try {
  const look = localStorage.getItem("look");
  if (look) document.documentElement.dataset.look = look;
} catch { /* private window */ }
