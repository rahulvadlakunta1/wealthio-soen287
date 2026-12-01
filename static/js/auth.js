// Log in and Create account forms (each page has one of them).
//
// The checks here only give quick feedback. The server checks everything
// again (validation.py), because a request can be sent without this page.

// Whichever form is on this page (register.html or login.html).
const authForm = document.getElementById("register-form") || document.getElementById("login-form");
const isRegister = authForm.id === "register-form";

// Returns { field: message } for anything wrong; {} if the form is fine.
function checkAuthForm(values) {
  const errors = {};
  if (isRegister && !values.name.trim()) errors.name = "Required.";
  // Same email pattern as EMAIL_RE in validation.py.
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email.trim())) errors.email = "Enter a valid email address.";
  // Password strength rules only apply when creating an account.
  if (isRegister) {
    if (values.password.length < 8) errors.password = "Use at least 8 characters.";
    else if (!/[A-Za-z]/.test(values.password) || !/[0-9]/.test(values.password)) {
      errors.password = "Include at least one letter and one number.";
    }
  } else if (!values.password) {
    errors.password = "Enter your password.";
  }
  return errors;
}

authForm.addEventListener("submit", async (event) => {
  event.preventDefault(); // send it with fetch instead of a page reload
  showFormMessage(authForm, "");

  const values = Object.fromEntries(new FormData(authForm)); // { name, email, password }
  const errors = checkAuthForm(values);
  if (Object.keys(errors).length) {
    showErrors(authForm, errors);
    return;
  }
  clearErrors(authForm);

  const button = authForm.querySelector("button[type=submit]");
  button.disabled = true; // no double submits while waiting
  // data-endpoint on the <form> in the HTML: "/api/register" or "/api/login".
  const result = await api("POST", authForm.dataset.endpoint, values);
  button.disabled = false;

  if (result.ok) {
    window.location.href = "/dashboard"; // the server has set the session cookie
  } else if (result.data.errors) {
    showErrors(authForm, result.data.errors); // e.g. email already taken
  } else {
    // e.g. "Email or password is incorrect." or too many attempts
    showFormMessage(authForm, result.data.error || "Something went wrong. Please try again.");
  }
});

// Clear a field's error as soon as the user starts fixing it.
authForm.addEventListener("input", (event) => {
  const slot = document.getElementById(event.target.id + "-error");
  if (slot) slot.textContent = "";
  event.target.removeAttribute("aria-invalid");
});
