// Small helpers shared by every page. Each page loads this file first, so the
// functions below are available to the page's own script.

// "$1,234" (whole dollars). Negative numbers get a minus sign: "-$500".
function money(n) {
  const sign = n < 0 ? "-" : "";
  return sign + "$" + Math.round(Math.abs(n)).toLocaleString("en-US");
}

// "$1.2M", "$350K", "$900" for chart labels where space is tight.
function shortMoney(n) {
  const abs = Math.abs(n);
  const sign = n < 0 ? "-" : "";
  if (abs >= 1e6) {
    const millions = Math.round(abs / 1e5) / 10; // one decimal: 1.25M -> 1.3
    return sign + "$" + (Number.isInteger(millions) ? millions : millions.toFixed(1)) + "M"; // "$1M", not "$1.0M"
  }
  if (abs >= 1e3) return sign + "$" + Math.round(abs / 1e3) + "K";
  return sign + "$" + Math.round(abs);
}

// Call the JSON API. Always resolves (never throws), so callers can just
// check `ok`: { ok, status, data }. A network failure comes back as status 0.
async function api(method, url, body) {
  // The JSON content type is required by the server (see reject_cross_site_writes).
  const options = { method, headers: { "Content-Type": "application/json" } };
  if (body !== undefined) options.body = JSON.stringify(body); // object -> JSON text
  try {
    // fetch sends the request; the browser attaches the session cookie itself.
    const response = await fetch(url, options);
    let data = {};
    try {
      data = await response.json();
    } catch (e) {
      // the server always answers JSON, but don't crash if it somehow doesn't
    }
    return { ok: response.ok, status: response.status, data }; // ok = status 200-299
  } catch (e) {
    return { ok: false, status: 0, data: { error: "Can't reach the server. Check your connection." } };
  }
}

// Show server or client errors next to their fields.
// Each input has a sibling <p class="field-error" id="<input id>-error">.
// `errors` is { fieldName: "message" }; inputs are found by their name.
function showErrors(form, errors) {
  clearErrors(form);
  let first = null;
  for (const [field, message] of Object.entries(errors)) {
    const input = form.elements[field];
    const slot = input && document.getElementById(input.id + "-error");
    if (!slot) continue;
    slot.textContent = message; // textContent, never innerHTML: text stays text
    input.setAttribute("aria-invalid", "true"); // red border (CSS) + screen readers
    if (!first) first = input;
  }
  if (first) first.focus(); // put the cursor in the first field with a problem
}

// Remove every error message and red border from a form.
function clearErrors(form) {
  for (const slot of form.querySelectorAll(".field-error")) slot.textContent = "";
  for (const input of form.querySelectorAll("[aria-invalid]")) input.removeAttribute("aria-invalid");
}

// A message for the whole form (e.g. "Email or password is incorrect.").
function showFormMessage(form, message) {
  const box = form.querySelector(".form-message");
  if (box) box.textContent = message || "";
}
