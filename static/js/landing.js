// Public calculator on the landing page. Recalculates on every keystroke
// (the "input" event), with no page reload and no server call.

const calcForm = document.getElementById("calculator"); // the <form> in index.html

// [input name, lowest allowed, highest allowed, whole numbers only?]
const CALC_RULES = [
  ["age", 16, 100, true],
  ["invested", 0, 100000000, false],
  ["monthly", 0, 1000000, false],
  ["return", -20, 30, false],
  ["spending", 0, 1000000, false],
];

// Read and check every field. Returns the numbers, or null if any is invalid
// (and shows a message next to that field).
function readCalculator() {
  const values = {};
  const errors = {};
  for (const [name, low, high, whole] of CALC_RULES) {
    const raw = calcForm.elements[name].value.trim(); // the text in the box
    const n = Number(raw); // as a number (NaN if it isn't one)
    if (raw === "" || !Number.isFinite(n)) errors[name] = "Enter a number.";
    else if (whole && !Number.isInteger(n)) errors[name] = "Enter a whole number.";
    else if (n < low || n > high) errors[name] = `Between ${low.toLocaleString("en-US")} and ${high.toLocaleString("en-US")}.`;
    else values[name] = n;
  }
  // Only highlight problems; don't steal focus while the visitor is typing.
  clearErrors(calcForm);
  for (const [name, message] of Object.entries(errors)) {
    const input = calcForm.elements[name];
    document.getElementById(input.id + "-error").textContent = message;
    input.setAttribute("aria-invalid", "true");
  }
  return Object.keys(errors).length ? null : values;
}

// Recompute and redraw the freedom age, freedom number and chart.
function updateCalculator() {
  const v = readCalculator(); // v = the five numbers, or null
  const ageOut = document.getElementById("calc-free-age");
  const noteOut = document.getElementById("calc-free-note");
  const targetOut = document.getElementById("calc-target");
  if (!v) {
    ageOut.textContent = "–";
    noteOut.textContent = "Fix the highlighted field.";
    targetOut.textContent = "–";
    return;
  }

  // The calculator is one investment account.
  const accounts = [{ type: "investment", balance: v.invested, monthly_contribution: v.monthly, annual_return: v.return }];
  const target = Projection.freedomNumber(v.spending);
  const months = Projection.monthsToFreedom(accounts, v.spending);

  targetOut.textContent = v.spending > 0 ? money(target) : "–";
  // Four outcomes: no spending entered / never / already free / free at some age.
  if (v.spending === 0) {
    ageOut.textContent = "–";
    noteOut.textContent = "Enter what you spend each month.";
  } else if (months === null) {
    ageOut.textContent = "Not within 80 years";
    noteOut.textContent = "Try investing a little more each month.";
  } else if (months === 0) {
    ageOut.textContent = "Today";
    noteOut.textContent = "Your investments already cover your spending.";
  } else {
    ageOut.textContent = "Age " + Math.floor(v.age + months / 12);
    noteOut.textContent = `In ${(months / 12).toFixed(1)} years, around ${new Date().getFullYear() + Math.floor(months / 12)}`;
  }

  // Chart: to age 65, or a few years past the freedom date if that's later.
  const freeYears = months === null ? 0 : Math.ceil(months / 12);
  const years = Math.min(80, Math.max(65 - v.age, freeYears + 5, 10));
  const points = Projection.yearlySeries(accounts, years);
  drawChart(document.getElementById("calc-chart"), points, v.spending > 0 ? target : 0, (y) => "Age " + (v.age + y));
}

calcForm.addEventListener("input", updateCalculator); // every keystroke
calcForm.addEventListener("submit", (event) => event.preventDefault()); // Enter shouldn't reload the page
updateCalculator(); // first draw, with the default values in the HTML
