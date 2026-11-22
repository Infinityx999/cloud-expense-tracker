// Shared UI behaviour: confirmation dialogs, auto-dismiss flashes, auto-submit inputs.
(function () {
  "use strict";

  // Confirmation dialog for any <form data-confirm="...">
  const modalEl = document.getElementById("confirmModal");
  if (modalEl && window.bootstrap) {
    const modal = new bootstrap.Modal(modalEl);
    const text = document.getElementById("confirmModalText");
    const ok = document.getElementById("confirmModalOk");
    let pending = null;

    document.addEventListener("submit", function (e) {
      const form = e.target;
      if (!form.matches("form[data-confirm]") || form.dataset.confirmed === "1") return;
      e.preventDefault();
      pending = form;
      text.textContent = form.dataset.confirm;
      modal.show();
    });

    ok.addEventListener("click", function () {
      if (!pending) return;
      pending.dataset.confirmed = "1";
      modal.hide();
      pending.submit();
    });
  }

  // Auto-dismiss success/info flashes after 5s (errors stay until closed).
  document.querySelectorAll(".flash.alert-success, .flash.alert-info").forEach(function (el) {
    setTimeout(function () {
      if (window.bootstrap) bootstrap.Alert.getOrCreateInstance(el).close();
    }, 5000);
  });

  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });
})();
