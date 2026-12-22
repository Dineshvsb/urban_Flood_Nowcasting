/* Authentication forms: password visibility, live strength meter, live validation, submit spinner. */
(function () {
  "use strict";

  const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
  const USERNAME_RE = /^[A-Za-z0-9_.-]{3,64}$/;

  function evaluateStrength(pw) {
    const checks = {
      length: pw.length >= 8,
      upperLower: /[A-Z]/.test(pw) && /[a-z]/.test(pw),
      digit: /\d/.test(pw),
      symbol: /[^A-Za-z0-9]/.test(pw),
    };
    const score = Object.values(checks).filter(Boolean).length;
    const labels = ["Very weak", "Weak", "Fair", "Strong", "Excellent"];
    const colors = ["#EF4444", "#EF4444", "#F59E0B", "#3B82F6", "#22C55E"];
    return { checks, score, label: pw ? labels[score] : "Enter a password", color: colors[score] };
  }

  function setFieldState(input, errorEl, errorMsg) {
    if (!input) return true;
    if (errorMsg) {
      input.classList.add("is-invalid");
      input.classList.remove("is-valid");
      if (errorEl) errorEl.textContent = errorMsg;
      return false;
    }
    input.classList.remove("is-invalid");
    if (input.value.trim()) input.classList.add("is-valid");
    if (errorEl) errorEl.textContent = "";
    return true;
  }

  function attachSubmitLoading(form) {
    const btn = form.querySelector('button[type="submit"]');
    if (!btn) return;
    btn.disabled = true;
    const label = btn.getAttribute("data-loading-text") || "Processing...";
    btn.innerHTML = `<span class="sc-spinner"></span><span>${label}</span>`;
  }

  function initPasswordToggles() {
    document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetId = btn.getAttribute("data-toggle-password");
        const input = document.getElementById(targetId);
        if (!input) return;
        const showing = input.type === "text";
        input.type = showing ? "password" : "text";
        btn.setAttribute("aria-label", showing ? "Show password" : "Hide password");
        btn.innerHTML = showing ? '<i class="bi bi-eye"></i>' : '<i class="bi bi-eye-slash"></i>';
      });
    });
  }

  function initLoginForm() {
    const form = document.getElementById("loginForm");
    if (!form) return;
    const idInput = document.getElementById("loginIdentifier");
    const pwInput = document.getElementById("loginPassword");
    const idErr = document.getElementById("loginIdentifierError");
    const pwErr = document.getElementById("loginPasswordError");

    const validateId = () => setFieldState(idInput, idErr, idInput.value.trim().length < 3 ? "Enter a valid username or email (min 3 characters)." : "");
    const validatePw = () => setFieldState(pwInput, pwErr, pwInput.value.length < 1 ? "Password is required." : "");

    idInput.addEventListener("input", validateId);
    pwInput.addEventListener("input", validatePw);

    form.addEventListener("submit", (e) => {
      const ok = validateId() & validatePw();
      if (!ok) {
        e.preventDefault();
        return;
      }
      attachSubmitLoading(form);
    });
  }

  function initRegisterOrPasswordForm(formId, pwId, confirmId, strengthPrefix) {
    const form = document.getElementById(formId);
    if (!form) return;
    const pwInput = document.getElementById(pwId);
    const confirmInput = document.getElementById(confirmId);
    const pwErr = document.getElementById(`${pwId}Error`);
    const confirmErr = document.getElementById(`${confirmId}Error`);
    const barNodes = document.querySelectorAll(`[data-strength-bar="${strengthPrefix}"]`);
    const labelNode = document.getElementById(`${strengthPrefix}Label`);

    const updateMeter = () => {
      const result = evaluateStrength(pwInput.value);
      barNodes.forEach((bar, idx) => {
        bar.style.background = idx < result.score ? result.color : "rgba(148,163,184,0.2)";
      });
      if (labelNode) {
        labelNode.textContent = result.label;
        labelNode.style.color = pwInput.value ? result.color : "var(--text-secondary)";
      }
      Object.entries(result.checks).forEach(([key, met]) => {
        const li = document.querySelector(`[data-pw-check="${strengthPrefix}-${key}"]`);
        if (li) {
          li.classList.toggle("met", met);
          const icon = li.querySelector("i");
          if (icon) icon.className = met ? "bi bi-check-circle-fill" : "bi bi-circle";
        }
      });
    };

    const validatePw = () => {
      updateMeter();
      return setFieldState(pwInput, pwErr, pwInput.value.length < 8 ? "Use at least 8 characters." : "");
    };
    const validateConfirm = () => {
      if (!confirmInput.value) return setFieldState(confirmInput, confirmErr, "Please confirm your password.");
      return setFieldState(confirmInput, confirmErr, confirmInput.value !== pwInput.value ? "Passwords do not match." : "");
    };

    pwInput.addEventListener("input", () => {
      validatePw();
      if (confirmInput.value) validateConfirm();
    });
    confirmInput.addEventListener("input", validateConfirm);

    // Optional registration-specific fields
    const nameInput = document.getElementById("regFullName");
    const userInput = document.getElementById("regUsername");
    const emailInput = document.getElementById("regEmail");
    const validateName = () => (!nameInput ? true : setFieldState(nameInput, document.getElementById("regFullNameError"), nameInput.value.trim().length < 2 ? "Enter your full name (min 2 characters)." : ""));
    const validateUser = () => (!userInput ? true : setFieldState(userInput, document.getElementById("regUsernameError"), !USERNAME_RE.test(userInput.value.trim()) ? "3-64 chars: letters, numbers, dots, underscores, or hyphens." : ""));
    const validateEmail = () => (!emailInput ? true : setFieldState(emailInput, document.getElementById("regEmailError"), !EMAIL_RE.test(emailInput.value.trim()) ? "Enter a valid email address." : ""));

    if (nameInput) nameInput.addEventListener("input", validateName);
    if (userInput) userInput.addEventListener("input", validateUser);
    if (emailInput) emailInput.addEventListener("input", validateEmail);

    form.addEventListener("submit", (e) => {
      const ok = validateName() & validateUser() & validateEmail() & validatePw() & validateConfirm();
      if (!ok) {
        e.preventDefault();
        if (window.UFI) window.UFI.toast("Please correct the highlighted fields.", "error", "Validation Error");
        return;
      }
      attachSubmitLoading(form);
    });
    updateMeter();
  }

  document.addEventListener("DOMContentLoaded", () => {
    initPasswordToggles();
    initLoginForm();
    initRegisterOrPasswordForm("registerForm", "regPassword", "regConfirmPassword", "regStrength");
    initRegisterOrPasswordForm("changePasswordForm", "newPassword", "confirmNewPassword", "pwChangeStrength");
  });
})();
