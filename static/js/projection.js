// The compounding maths, used by the landing page and the dashboard.
//
// Rules:
//  - The annual return is a true yearly rate. The monthly rate is the 12th
//    root:  (1 + annual)^(1/12) - 1.  NOT annual / 12: 7% / 12 compounded
//    monthly is really 7.23% a year, which quietly overstates every projection.
//  - Deposits are added at the end of each month.
//  - Cash and debt count toward net worth at face value. They never grow:
//    money in a chequing account doesn't earn 7%.
//  - Freedom number = 25 x yearly spending (the "4% rule": taking out 4% a
//    year covers your spending). The freedom date is the first month your
//    INVESTED accounts (savings, investments, retirement) reach it.

// Everything is wrapped in a function that runs once and returns only the
// parts other files need, as one object: Projection.monthlyRate(...),
// Projection.TYPES, etc. The helpers inside don't leak into the page.
const Projection = (function () {
  // grows: earns a return each month. sign: +1 adds to net worth, -1 subtracts.
  const TYPES = {
    cash: { label: "Cash / chequing", grows: false, sign: 1 },
    savings: { label: "Savings", grows: true, sign: 1 },
    investment: { label: "Investments", grows: true, sign: 1 },
    retirement: { label: "Retirement", grows: true, sign: 1 },
    debt: { label: "Debt", grows: false, sign: -1 },
  };

  const MAX_MONTHS = 80 * 12; // never look further than 80 years ahead

  // 7 -> 0.005654 (0.5654% a month). Math.pow(x, 1/12) is the 12th root.
  function monthlyRate(annualPercent) {
    return Math.pow(1 + annualPercent / 100, 1 / 12) - 1;
  }

  // Value of one growing account after `months` months.
  function futureValue(balance, monthly, annualPercent, months) {
    const r = monthlyRate(annualPercent);
    if (r === 0) return balance + monthly * months; // avoid dividing by zero
    const growth = Math.pow(1 + r, months); // how much $1 grows to over the period
    // Starting balance grown, plus every monthly deposit grown from the month
    // it went in (the standard future-value-of-a-series formula).
    return balance * growth + monthly * ((growth - 1) / r);
  }

  // Net worth and invested total, `months` from now, across all accounts.
  function snapshot(accounts, months) {
    let netWorth = 0;
    let invested = 0;
    for (const a of accounts) {
      const type = TYPES[a.type];
      if (!type) continue; // unknown type: ignore rather than crash
      if (type.grows) {
        const value = futureValue(a.balance, a.monthly_contribution, a.annual_return, months);
        netWorth += value;
        invested += value;
      } else {
        netWorth += type.sign * a.balance; // cash adds, debt subtracts; not "invested"
      }
    }
    return { netWorth, invested };
  }

  // e.g. $3,000/month -> $36,000/year -> $900,000.
  function freedomNumber(monthlySpending) {
    return monthlySpending * 12 * 25;
  }

  // First month when snapshot(...)[key] reaches target, or null if not
  // within 80 years. key is "invested" or "netWorth".
  function firstMonthReaching(accounts, key, target) {
    // Step forward one month at a time (at most 960 steps).
    for (let m = 0; m <= MAX_MONTHS; m++) {
      if (snapshot(accounts, m)[key] >= target) return m;
    }
    return null;
  }

  // Months until invested >= freedom number, or null if not within 80 years.
  function monthsToFreedom(accounts, monthlySpending) {
    if (!(monthlySpending > 0)) return null;
    return firstMonthReaching(accounts, "invested", freedomNumber(monthlySpending));
  }

  // Net-worth milestones and when each is reached: [{ amount, months }, ...]
  // months is 0 if already reached, null if not within 80 years.
  const MILESTONES = [100000, 250000, 500000, 1000000];
  function milestones(accounts) {
    return MILESTONES.map((amount) => ({ amount, months: firstMonthReaching(accounts, "netWorth", amount) }));
  }

  // One point per year for the chart.
  function yearlySeries(accounts, years) {
    const points = [];
    for (let y = 0; y <= years; y++) {
      const s = snapshot(accounts, y * 12);
      points.push({ year: y, netWorth: s.netWorth, invested: s.invested });
    }
    return points;
  }

  // The public parts, available as Projection.<name>.
  return { TYPES, MAX_MONTHS, monthlyRate, futureValue, snapshot, freedomNumber, monthsToFreedom, milestones, yearlySeries };
})();
