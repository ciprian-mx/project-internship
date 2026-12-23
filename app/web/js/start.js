// Opens the app. When one of its files did not arrive, the page loads itself again, up to three times.
const tries = () => +(sessionStorage.getItem("tries") || 0);

import("./main.js").then(() => sessionStorage.removeItem("tries"), (e) => {
  console.error(e);
  if (tries() < 3) {
    sessionStorage.setItem("tries", tries() + 1);
    return setTimeout(() => location.reload(), 500);
  }
  sessionStorage.removeItem("tries");
  const at = document.querySelector(".loading");
  if (at) at.textContent = "The page did not load completely. Reload it. If that does not help, stop the app and start it again, or open the page in a newer browser.";
});
