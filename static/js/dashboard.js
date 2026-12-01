// The signed-in dashboard: create, read, update and delete your accounts and
// your income, with the projection recalculated live in the browser.
//
// Data flow:
//   1. On load, fetch the user (/api/me), their accounts (/api/accounts) and
//      their income sources (/api/incomes).
//   2. `accounts` and `incomes` below are the saved lists. Every change goes to
//      the server first; a list is only updated once the server says it worked.
//   3. render() redraws everything from those lists. While you type in a form,
//      the summary previews your unsaved numbers ("live as you type").

// Uses money(), api(), showErrors()... from common.js, Projection from
// projection.js and drawChart() from chart.js. dashboard.html loads those
// files first.

let accounts = []; // saved accounts, exactly as the server returned them
let incomes = []; // saved income sources
let profile = { age: null, monthly_spending: null }; // saved age and monthly spending
let editingId = null; // account being edited, or null when adding
let editingIncomeId = null; // income source being edited, or null when adding

// The page elements used throughout, looked up once by their id in dashboard.html.
const profileForm = document.getElementById("profile-form");
const accountForm = document.getElementById("account-form");
const incomeForm = document.getElementById("income-form");
const searchInput = document.getElementById("filter-search");
const typeFilter = document.getElementById("filter-type");

// Field rules: the same ranges the server enforces in validation.py.
const ACCOUNT_RULES = {
  balance: [0, 100000000],
  monthly_contribution: [0, 1000000],
  annual_return: [-20, 30],
};

// ================================================================ helpers

// Any 401 means the session ended (logged out elsewhere, or expired).
function goToLoginIf401(result) {
  if (result.status === 401) window.location.href = "/login";
  return result.status === 401;
}

function isFlat(type) {
  return !Projection.TYPES[type].grows; // cash and debt don't grow
}

// errors is { field: message }; empty means everything is valid.
function hasErrors(errors) {
  return Object.keys(errors).length > 0;
}

// A small button for a table row or list item.
function rowButton(text, label, className, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className + " small";
  button.textContent = text;
  button.setAttribute("aria-label", label); // read by screen readers, e.g. "Edit TFSA"
  button.addEventListener("click", onClick);
  return button;
}

// "Age 31 · 2030" (or "In 4.5 yrs · 2030" if there's no age yet).
function whenLabel(months, age) {
  const years = months / 12;
  const year = new Date().getFullYear() + Math.floor(years);
  return (age ? "Age " + Math.floor(age + years) : `In ${years.toFixed(1)} yrs`) + " · " + year;
}

// ================================================================ reading the forms
// Each returns { values, errors }. The checks only give quick feedback;
// the server checks everything again.

function readAccountForm() {
  const f = accountForm.elements; // the form's inputs, by their name attribute
  // Number("") is 0 and Number("abc") is NaN, so the raw text is checked below too.
  const values = {
    name: f.name.value.trim(),
    type: f.type.value,
    balance: Number(f.balance.value),
    monthly_contribution: Number(f.monthly_contribution.value),
    annual_return: Number(f.annual_return.value),
  };
  const errors = {};
  if (!values.name) errors.name = "Required.";
  else if (values.name.length > 60) errors.name = "Keep it under 60 characters.";
  // hasOwn, not `in`: "toString" in {} is true (it's inherited), so `in`
  // would accept a type that isn't one of ours.
  if (!Object.hasOwn(Projection.TYPES, values.type)) {
    errors.type = "Pick an account type.";
    return { values, errors };
  }
  const flat = isFlat(values.type);
  if (flat) {
    // These fields are disabled for cash and debt, so they're not checked.
    values.monthly_contribution = 0;
    values.annual_return = 0;
  }
  // Check each number against its [low, high] range from ACCOUNT_RULES.
  for (const [field, [low, high]] of Object.entries(ACCOUNT_RULES)) {
    if (flat && field !== "balance") continue;
    const raw = f[field].value.trim();
    if (raw === "" || !Number.isFinite(values[field])) errors[field] = "Enter a number.";
    else if (values[field] < low || values[field] > high) {
      errors[field] = `Between ${low.toLocaleString("en-US")} and ${high.toLocaleString("en-US")}.`;
    }
  }
  return { values, errors };
}

// Name and monthly amount, same rules as validation.income on the server.
function readIncomeForm() {
  const f = incomeForm.elements;
  const values = { name: f.name.value.trim(), monthly_amount: Number(f.monthly_amount.value) };
  const errors = {};
  if (!values.name) errors.name = "Required.";
  else if (values.name.length > 60) errors.name = "Keep it under 60 characters.";
  const raw = f.monthly_amount.value.trim();
  if (raw === "" || !Number.isFinite(values.monthly_amount)) errors.monthly_amount = "Enter a number.";
  else if (values.monthly_amount < 0 || values.monthly_amount > 1000000) errors.monthly_amount = "Between 0 and 1,000,000.";
  return { values, errors };
}

// Age and monthly spending, same rules as validation.profile on the server.
function readProfileForm() {
  const f = profileForm.elements;
  const age = Number(f.age.value);
  const spending = Number(f.monthly_spending.value);
  const errors = {};
  if (!Number.isInteger(age) || age < 16 || age > 100) errors.age = "Enter a whole number from 16 to 100.";
  if (f.monthly_spending.value.trim() === "" || !Number.isFinite(spending) || spending < 0 || spending > 1000000) {
    errors.monthly_spending = "Enter an amount from 0 to 1,000,000.";
  }
  return { values: { age, monthly_spending: spending }, errors };
}

// ================================================================ live preview
// The numbers the summary should use: what's saved, replaced or extended by
// whatever valid values are typed into a form right now.

// Returns { list, preview }: the list to calculate with, and whether it
// includes unsaved values (which shows the "unsaved changes" badge).
function withPreview(list, form, readForm, editing) {
  const { values, errors } = readForm();
  const typed = form.elements.name.value.trim() !== "" || editing !== null;
  // Empty or invalid form: use the saved list as is.
  if (!typed || hasErrors(errors)) return { list, preview: false };
  // Editing: swap the typed values into that record ({ ...r, ...values } = r with values on top).
  if (editing) return { list: list.map((r) => (r.id === editing ? { ...r, ...values } : r)), preview: true };
  // Adding: the saved list plus the one being typed.
  return { list: [...list, values], preview: true };
}

// The profile to calculate with: the typed one if valid, otherwise the saved one.
function currentProfile() {
  const typed = readProfileForm();
  if (hasErrors(typed.errors)) return { ...profile, preview: false };
  const changed = typed.values.age !== profile.age || typed.values.monthly_spending !== profile.monthly_spending;
  return { ...typed.values, preview: changed };
}

// ================================================================ render

// Redraw the whole dashboard from the current data. Called after every save,
// delete and edit.
function render() {
  renderTable();
  renderIncomeList();
  renderSummary();
}

// The top cards (net worth, freedom date, milestones, chart, cash flow).
// Also called on every keystroke in a form, for the live preview.
function renderSummary() {
  const acc = withPreview(accounts, accountForm, readAccountForm, editingId);
  const inc = withPreview(incomes, incomeForm, readIncomeForm, editingIncomeId);
  const me = currentProfile();
  document.getElementById("preview-badge").hidden = !(acc.preview || inc.preview || me.preview);

  renderNumbers(acc.list, me);
  renderCashFlow(acc.list, inc.list, me.monthly_spending);
}

// Net worth, freedom number, freedom date, chart and milestones.
function renderNumbers(list, me) {
  const { age, monthly_spending: spending } = me; // pull two fields out of `me`
  const today = Projection.snapshot(list, 0); // 0 months from now = today
  document.getElementById("sum-networth").textContent = money(today.netWorth);
  document.getElementById("sum-invested").textContent = money(today.invested);

  const freeOut = document.getElementById("sum-free");
  const noteOut = document.getElementById("sum-free-note");
  const targetOut = document.getElementById("sum-target");
  freeOut.className = "stat-value";

  // Freedom date: four cases (no spending yet / never / already / in N months).
  let months = null;
  if (!(spending > 0)) {
    targetOut.textContent = "–";
    freeOut.textContent = "–";
    noteOut.textContent = "Add your age and monthly spending.";
  } else {
    targetOut.textContent = money(Projection.freedomNumber(spending));
    months = Projection.monthsToFreedom(list, spending);
    if (months === null) {
      freeOut.textContent = "Not within 80 years";
      freeOut.classList.add("bad");
      noteOut.textContent = "Adding to an invested account each month moves this.";
    } else if (months === 0) {
      freeOut.textContent = "Today";
      freeOut.classList.add("good");
      noteOut.textContent = "Your investments already cover your spending.";
    } else {
      const years = months / 12;
      freeOut.textContent = age ? "Age " + Math.floor(age + years) : `In ${years.toFixed(1)} yrs`;
      freeOut.classList.add("good");
      noteOut.textContent = `In ${years.toFixed(1)} years, around ${new Date().getFullYear() + Math.floor(years)}`;
    }
  }

  // Milestones: when net worth first reaches each amount.
  const reached = Projection.milestones(list);
  const listOut = document.getElementById("milestones");
  listOut.replaceChildren(); // empty the list, then add one <li> per milestone
  for (const m of reached) {
    const li = document.createElement("li");
    const amount = document.createElement("span");
    amount.className = "m-amount";
    amount.textContent = shortMoney(m.amount);
    const when = document.createElement("span");
    when.className = "m-when";
    if (m.months === 0) {
      when.textContent = "Reached";
      li.classList.add("reached");
    } else if (m.months === null) {
      when.textContent = "Not within 80 years";
    } else {
      when.textContent = whenLabel(m.months, age);
    }
    li.append(amount, when);
    listOut.append(li);
  }

  // Chart: to age 65 (or 40 years without an age), longer if freedom is later.
  const baseYears = age ? Math.max(10, 65 - age) : 40;
  const years = Math.min(80, Math.max(baseYears, months === null ? 0 : Math.ceil(months / 12) + 5));
  const points = Projection.yearlySeries(list, years);
  const label = age ? (y) => "Age " + (age + y) : (y) => "Year " + y;
  const marks = reached.filter((m) => m.months > 0).map((m) => ({ year: m.months / 12, value: m.amount }));
  const target = spending > 0 ? Projection.freedomNumber(spending) : 0;
  drawChart(document.getElementById("dash-chart"), points, target, label, marks);
}

// Total income, what's left after spending, savings rate, and whether the
// accounts are set to receive more (or less) than what's left.
function renderCashFlow(accountList, incomeList, spending) {
  // reduce() adds up a list: start at 0, add each item's amount.
  const totalIncome = incomeList.reduce((sum, i) => sum + i.monthly_amount, 0);
  // What the growing accounts are set to receive each month.
  const planned = accountList.reduce((sum, a) => sum + (Projection.TYPES[a.type].grows ? a.monthly_contribution : 0), 0);

  const incomeOut = document.getElementById("cf-income");
  const leftOut = document.getElementById("cf-left");
  const rateOut = document.getElementById("cf-rate");
  const note = document.getElementById("cf-note");

  incomeOut.textContent = incomeList.length ? money(totalIncome) + "/mo" : "–";
  // Not enough data yet: show dashes and say what's missing.
  if (!incomeList.length || !(spending >= 0) || spending === null) {
    leftOut.textContent = "–";
    leftOut.className = "";
    rateOut.textContent = "–";
    note.textContent = incomeList.length
      ? "Add your monthly spending to see what's left."
      : "Add your income to see what's left after spending.";
    return;
  }

  const left = totalIncome - spending;
  leftOut.textContent = money(left) + "/mo";
  leftOut.className = left < 0 ? "bad" : "good"; // red or green (style.css)
  // Savings rate = what's left as a % of income.
  rateOut.textContent = totalIncome > 0 ? Math.round((left / totalIncome) * 100) + "%" : "–";

  if (left < 0) {
    note.textContent = "You're spending more than you earn each month.";
  } else if (planned > left) {
    note.textContent = `Your accounts are set to receive ${money(planned)} a month, but only ${money(left)} is left after spending.`;
  } else if (planned < left) {
    note.textContent = `${money(left - planned)} a month isn't going into any account yet.`;
  } else {
    note.textContent = "Everything left after spending goes into your accounts.";
  }
}

// ================================================================ accounts table

// The accounts table, filtered by the search box and the type dropdown.
function renderTable() {
  const body = document.getElementById("accounts-body");
  const search = searchInput.value.trim().toLowerCase();
  const type = typeFilter.value; // "" = all types
  // Keep accounts that match the type (if one is picked) and contain the search text.
  const shown = accounts.filter((a) => (!type || a.type === type) && a.name.toLowerCase().includes(search));

  body.replaceChildren(); // remove the old rows
  for (const account of shown) body.append(accountRow(account));

  // Running total of what's shown. Debt subtracts.
  const total = shown.reduce((sum, a) => sum + Projection.TYPES[a.type].sign * a.balance, 0);
  document.getElementById("filtered-total").textContent = money(total);
  document.getElementById("filtered-count").textContent =
    shown.length === accounts.length ? `${accounts.length} accounts` : `Showing ${shown.length} of ${accounts.length}`;

  const empty = document.getElementById("accounts-empty");
  empty.hidden = shown.length > 0;
  empty.textContent = accounts.length === 0 ? "No accounts yet. Add your first one above." : "No accounts match your search.";
  document.querySelector(".accounts-table tfoot").hidden = shown.length === 0;
}

// One table row. Built with createElement + textContent, never innerHTML,
// so an account named <img src=x onerror=alert(1)> shows up as plain text.
function accountRow(account) {
  const type = Projection.TYPES[account.type];
  const row = document.createElement("tr");
  if (account.id === editingId) row.classList.add("is-editing");

  // Adds one <td> to the row.
  const cell = (text, label, className) => {
    const td = document.createElement("td");
    td.textContent = text;
    td.dataset.label = label; // shown as the label on phones (see CSS)
    if (className) td.className = className;
    row.append(td);
  };
  cell(account.name, "Name");
  cell(type.label, "Type");
  cell(type.sign < 0 ? money(-account.balance) : money(account.balance), "Balance", type.sign < 0 ? "num amount-debt" : "num");
  cell(type.grows ? money(account.monthly_contribution) : "–", "Each month", "num");
  cell(type.grows ? account.annual_return + "%" : "–", "Return", "num");

  // Last cell: the Edit and Delete buttons.
  const actions = document.createElement("td");
  actions.className = "num";
  const wrap = document.createElement("div");
  wrap.className = "row-actions";
  wrap.append(
    rowButton("Edit", "Edit " + account.name, "secondary", () => startEditing(account)),
    rowButton("Delete", "Delete " + account.name, "danger", () => deleteAccount(account))
  );
  actions.append(wrap);
  row.append(actions);
  return row;
}

// ================================================================ accounts: add, edit, delete

// Back to "Add an account" mode with an empty form.
function resetAccountForm() {
  editingId = null;
  accountForm.reset(); // clears every input
  clearErrors(accountForm);
  showFormMessage(accountForm, "");
  document.getElementById("account-form-title").textContent = "Add an account";
  document.getElementById("acc-submit").textContent = "Add account";
  document.getElementById("acc-cancel").hidden = true;
  syncTypeFields();
  render();
}

// Edit button: fill the form with this account and switch it to "Save changes".
function startEditing(account) {
  editingId = account.id;
  const f = accountForm.elements;
  f.name.value = account.name;
  f.type.value = account.type;
  f.balance.value = account.balance;
  f.monthly_contribution.value = account.monthly_contribution;
  f.annual_return.value = account.annual_return;
  clearErrors(accountForm);
  document.getElementById("account-form-title").textContent = "Edit " + account.name;
  document.getElementById("acc-submit").textContent = "Save changes";
  document.getElementById("acc-cancel").hidden = false;
  syncTypeFields();
  render();
  accountForm.scrollIntoView({ behavior: "smooth", block: "start" });
  f.name.focus();
}

// Cash and debt don't grow: grey out their monthly and return fields.
function syncTypeFields() {
  const type = accountForm.elements.type.value;
  const flat = isFlat(type);
  accountForm.elements.monthly_contribution.disabled = flat;
  accountForm.elements.annual_return.disabled = flat;
  document.getElementById("acc-flat-hint").hidden = !flat;
  document.getElementById("acc-balance-label").textContent = type === "debt" ? "Amount owed ($)" : "Balance ($)";
}

// Add / Save button on the account form.
accountForm.addEventListener("submit", async (event) => {
  event.preventDefault(); // stay on the page; the data is sent with fetch below
  showFormMessage(accountForm, "");
  const { values, errors } = readAccountForm();
  if (hasErrors(errors)) {
    showErrors(accountForm, errors);
    return; // nothing is sent
  }

  const button = document.getElementById("acc-submit");
  button.disabled = true; // no double submits while waiting
  // Editing -> PUT (update); adding -> POST (create).
  const result = editingId
    ? await api("PUT", `/api/accounts/${encodeURIComponent(editingId)}`, values)
    : await api("POST", "/api/accounts", values);
  button.disabled = false;
  if (goToLoginIf401(result)) return;

  if (result.ok) {
    // Use the record the server sent back (it has the id and timestamps).
    const saved = result.data.item;
    if (editingId) accounts = accounts.map((a) => (a.id === saved.id ? saved : a));
    else accounts.push(saved);
    resetAccountForm(); // also redraws
  } else if (result.data.errors) {
    showErrors(accountForm, result.data.errors); // the server's field messages
  } else {
    showFormMessage(accountForm, result.data.error || "Couldn't save. Please try again.");
  }
});

// Delete button: ask first, then DELETE on the server, then drop it locally.
async function deleteAccount(account) {
  if (!confirm(`Delete "${account.name}"? This can't be undone.`)) return;
  const result = await api("DELETE", `/api/accounts/${encodeURIComponent(account.id)}`);
  if (goToLoginIf401(result)) return;
  if (!result.ok && result.status !== 404) {
    alert(result.data.error || "Couldn't delete. Please try again.");
    return;
  }
  // 404 means it's already gone (e.g. deleted in another tab): drop it too.
  accounts = accounts.filter((a) => a.id !== account.id);
  if (editingId === account.id) resetAccountForm();
  else render();
}

document.getElementById("acc-cancel").addEventListener("click", resetAccountForm);
accountForm.addEventListener("input", renderSummary); // live preview while typing
// Changing the type dropdown greys out / enables the monthly and return fields.
accountForm.elements.type.addEventListener("change", () => {
  syncTypeFields();
  renderSummary();
});

// ================================================================ income: list, add, edit, delete
// Same pattern as accounts above, with two fields (name, monthly amount).

// One <li> per income source, built with textContent (same XSS rule as accountRow).
function renderIncomeList() {
  const list = document.getElementById("income-list");
  list.replaceChildren();
  for (const income of incomes) {
    const li = document.createElement("li");
    if (income.id === editingIncomeId) li.classList.add("is-editing");
    const name = document.createElement("span");
    name.className = "i-name";
    name.textContent = income.name;
    const amount = document.createElement("span");
    amount.className = "i-amount";
    amount.textContent = money(income.monthly_amount) + "/mo";
    li.append(
      name,
      amount,
      rowButton("Edit", "Edit " + income.name, "secondary", () => startEditingIncome(income)),
      rowButton("Delete", "Delete " + income.name, "danger", () => deleteIncome(income))
    );
    list.append(li);
  }
  document.getElementById("income-empty").hidden = incomes.length > 0; // "No income yet" message
}

function resetIncomeForm() {
  editingIncomeId = null;
  incomeForm.reset();
  clearErrors(incomeForm);
  showFormMessage(incomeForm, "");
  document.getElementById("income-form-title").textContent = "Add income";
  document.getElementById("inc-submit").textContent = "Add income";
  document.getElementById("inc-cancel").hidden = true;
  render();
}

function startEditingIncome(income) {
  editingIncomeId = income.id;
  incomeForm.elements.name.value = income.name;
  incomeForm.elements.monthly_amount.value = income.monthly_amount;
  clearErrors(incomeForm);
  document.getElementById("income-form-title").textContent = "Edit " + income.name;
  document.getElementById("inc-submit").textContent = "Save changes";
  document.getElementById("inc-cancel").hidden = false;
  render();
  incomeForm.elements.name.focus();
}

// Add / Save button on the income form (POST to create, PUT to update).
incomeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  showFormMessage(incomeForm, "");
  const { values, errors } = readIncomeForm();
  if (hasErrors(errors)) {
    showErrors(incomeForm, errors);
    return;
  }

  const button = document.getElementById("inc-submit");
  button.disabled = true;
  const result = editingIncomeId
    ? await api("PUT", `/api/incomes/${encodeURIComponent(editingIncomeId)}`, values)
    : await api("POST", "/api/incomes", values);
  button.disabled = false;
  if (goToLoginIf401(result)) return;

  if (result.ok) {
    const saved = result.data.item;
    if (editingIncomeId) incomes = incomes.map((i) => (i.id === saved.id ? saved : i));
    else incomes.push(saved);
    resetIncomeForm();
  } else if (result.data.errors) {
    showErrors(incomeForm, result.data.errors);
  } else {
    showFormMessage(incomeForm, result.data.error || "Couldn't save. Please try again.");
  }
});

async function deleteIncome(income) {
  if (!confirm(`Delete "${income.name}"?`)) return;
  const result = await api("DELETE", `/api/incomes/${encodeURIComponent(income.id)}`);
  if (goToLoginIf401(result)) return;
  if (!result.ok && result.status !== 404) {
    alert(result.data.error || "Couldn't delete. Please try again.");
    return;
  }
  incomes = incomes.filter((i) => i.id !== income.id);
  if (editingIncomeId === income.id) resetIncomeForm();
  else render();
}

document.getElementById("inc-cancel").addEventListener("click", resetIncomeForm);
incomeForm.addEventListener("input", renderSummary); // live preview while typing

// ================================================================ profile

// Save button on the profile form: PUT /api/profile.
profileForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const status = document.getElementById("profile-status");
  status.textContent = "";
  const { values, errors } = readProfileForm();
  if (hasErrors(errors)) {
    showErrors(profileForm, errors);
    return;
  }
  clearErrors(profileForm);
  const result = await api("PUT", "/api/profile", values);
  if (goToLoginIf401(result)) return;
  if (result.ok) {
    profile = result.data.profile;
    status.textContent = "Saved.";
    renderSummary();
  } else if (result.data.errors) {
    showErrors(profileForm, result.data.errors);
  } else {
    status.textContent = result.data.error || "Couldn't save.";
  }
});
profileForm.addEventListener("input", () => {
  document.getElementById("profile-status").textContent = ""; // hide the old "Saved."
  renderSummary();
});

// ================================================================ filters, logout, start

// The table re-filters on every keystroke in the search box.
searchInput.addEventListener("input", renderTable);
typeFilter.addEventListener("change", renderTable);

document.getElementById("logout").addEventListener("click", async () => {
  await api("POST", "/api/logout", {});
  window.location.href = "/"; // back to the landing page
});

// Page load: get the user, accounts and income, then draw everything.
async function start() {
  // Promise.all sends the three requests at the same time and waits for all of them.
  const [me, accountList, incomeList] = await Promise.all([
    api("GET", "/api/me"),
    api("GET", "/api/accounts"),
    api("GET", "/api/incomes"),
  ]);
  if (goToLoginIf401(me)) return;
  if (!me.ok || !accountList.ok || !incomeList.ok) {
    showFormMessage(accountForm, "Couldn't load your data. Refresh to try again.");
    return;
  }
  profile = me.data.user.profile;
  accounts = accountList.data.items;
  incomes = incomeList.data.items;
  document.getElementById("user-name").textContent = "Hi, " + me.data.user.name;
  // Put the saved profile back into its form fields.
  if (profile.age !== null) profileForm.elements.age.value = profile.age;
  if (profile.monthly_spending !== null) profileForm.elements.monthly_spending.value = profile.monthly_spending;
  syncTypeFields();
  render();
}

start(); // runs once, when the script loads
