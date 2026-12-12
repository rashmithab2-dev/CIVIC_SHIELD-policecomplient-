document.addEventListener("DOMContentLoaded", function () {
  const languageSelect = document.getElementById("languageSelect");
  if (languageSelect) {
    const saved = localStorage.getItem("civicshield_language") || "en";
    languageSelect.value = saved;
    languageSelect.addEventListener("change", function () {
      localStorage.setItem("civicshield_language", this.value);
    });
  }
});
