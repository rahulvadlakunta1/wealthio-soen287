// Draws the projection as an SVG line chart, built with DOM methods
// (document.createElementNS). No chart library.
//
// drawChart(svg, points, target, labelForYear, marks)
//   points:       [{ year, netWorth, invested }, ...] from Projection.yearlySeries
//   target:       freedom number (dashed line), or 0 to hide it
//   labelForYear: turns a year offset into an x-axis label, e.g. 10 -> "Age 35"
//   marks:        optional dots on the net-worth line: [{ year, value }, ...]
//                 (the milestones; year can be fractional, e.g. 7.5)

const SVG_NS = "http://www.w3.org/2000/svg"; // SVG elements need this namespace
const W = 640; // drawing width; the CSS scales the whole chart to fit the screen
const H = 280; // drawing height
const PAD = { top: 16, right: 16, bottom: 32, left: 64 }; // room for the axis labels

// Make an SVG element with these attributes, e.g. svgEl("line", { x1: 0, ... }).
function svgEl(tag, attributes) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attributes)) el.setAttribute(key, value);
  return el;
}

// Round a max value up to a tidy number so the y-axis reads 0 / 250K / 500K...
function niceMax(value) {
  if (value <= 0) return 1000;
  const magnitude = Math.pow(10, Math.floor(Math.log10(value)));
  for (const step of [1, 2, 2.5, 5, 10]) {
    if (step * magnitude >= value) return step * magnitude;
  }
  return 10 * magnitude;
}

function drawChart(svg, points, target, labelForYear, marks = []) {
  svg.replaceChildren(); // clear the previous drawing
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);

  const lastYear = points[points.length - 1].year || 1;
  const highest = Math.max(target, ...points.map((p) => Math.max(p.netWorth, p.invested)));
  const lowest = Math.min(0, ...points.map((p) => p.netWorth)); // debt can go below zero
  const top = niceMax(highest);

  // Convert a year / a dollar value into a pixel position on the chart.
  // (SVG's y grows downward, so bigger values get a smaller y.)
  const x = (year) => PAD.left + (year / lastYear) * (W - PAD.left - PAD.right);
  const y = (value) => PAD.top + ((top - value) / (top - lowest)) * (H - PAD.top - PAD.bottom);

  // Horizontal grid lines with dollar labels.
  for (let i = 0; i <= 4; i++) {
    const value = lowest + ((top - lowest) * i) / 4;
    svg.append(svgEl("line", { x1: PAD.left, x2: W - PAD.right, y1: y(value), y2: y(value), class: "grid" }));
    const label = svgEl("text", { x: PAD.left - 8, y: y(value) + 4, "text-anchor": "end", class: "axis" });
    label.textContent = shortMoney(value);
    svg.append(label);
  }

  // About five labels along the bottom.
  // The first label hangs right of its tick and the last hangs left, so
  // neither is cut off at the edge of the chart.
  const every = Math.max(1, Math.ceil(lastYear / 5));
  for (let year = 0; year <= lastYear; year += every) {
    const nearRightEdge = (lastYear - year) / lastYear < 0.08;
    const anchor = year === 0 ? "start" : nearRightEdge ? "end" : "middle";
    const label = svgEl("text", { x: x(year), y: H - 8, "text-anchor": anchor, class: "axis" });
    label.textContent = labelForYear(year);
    svg.append(label);
  }

  // Dashed horizontal line at the freedom number.
  if (target > 0) {
    svg.append(svgEl("line", { x1: PAD.left, x2: W - PAD.right, y1: y(target), y2: y(target), class: "target" }));
  }

  // One line through every yearly point. The path's "d" is a list of
  // commands: M = move to the first point, L = draw a line to the next.
  const line = (key, cls) => {
    const d = points.map((p, i) => `${i === 0 ? "M" : "L"}${x(p.year).toFixed(1)},${y(p[key]).toFixed(1)}`).join(" ");
    svg.append(svgEl("path", { d, class: cls }));
  };
  line("invested", "line-invested");
  line("netWorth", "line-networth");

  // A dot where net worth reaches each milestone.
  for (const mark of marks) {
    if (mark.year > lastYear) continue; // off the right edge of this chart
    svg.append(svgEl("circle", { cx: x(mark.year), cy: y(mark.value), r: 5, class: "milestone-dot" }));
  }
}
