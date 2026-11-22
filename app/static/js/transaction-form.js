// Switch category options when the user toggles Income / Expense; show selected receipt name.
(function () {
  "use strict";
  const mapEl = document.getElementById("categories-by-type");
  const select = document.querySelector("[data-category-select]");
  const radios = document.querySelectorAll("[data-type-radio]");
  if (mapEl && select && radios.length) {
    const map = JSON.parse(mapEl.textContent);
    const refresh = function () {
      const checked = document.querySelector("[data-type-radio]:checked");
      if (!checked) return;
      const current = select.value;
      const options = map[checked.value] || [];
      select.innerHTML = "";
      options.forEach(function (c) {
        const opt = document.createElement("option");
        opt.value = c;
        opt.textContent = c;
        select.appendChild(opt);
      });
      select.value = options.includes(current) ? current : options[0];
    };
    radios.forEach(function (r) { r.addEventListener("change", refresh); });
    refresh();
  }

  const input = document.querySelector(".dropzone input[type=file]");
  if (input) {
    input.addEventListener("change", function () {
      const zone = input.closest(".dropzone");
      const label = zone.querySelector("[data-file-label]");
      if (input.files.length) {
        label.textContent = input.files[0].name;
        zone.classList.add("has-file");
      }
    });
  }
})();
