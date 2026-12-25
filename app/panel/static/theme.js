// Motyw ustawiany przed pierwszym malowaniem strony (plik ładowany synchronicznie w <head>), więc bez mignięcia.
// Wybór z przełącznika jest w localStorage; bez wyboru działa ustawienie systemu (prefers-color-scheme w CSS).
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.add("js");
  try {
    var saved = window.localStorage.getItem("mdk-theme");
    if (saved === "light" || saved === "dark") { root.setAttribute("data-theme", saved); }
  } catch (e) { /* bez localStorage – motyw systemu */ }
})();
