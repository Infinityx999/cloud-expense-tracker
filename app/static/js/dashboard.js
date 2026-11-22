// Dashboard charts - data comes from the server (user's own transactions), never hard-coded.
(function () {
  "use strict";
  const dataEl = document.getElementById("chart-data");
  if (!dataEl || !window.Chart) return;
  const data = JSON.parse(dataEl.textContent);
  const symbol = document.body.dataset.currency || "₹";
  const money = (v) => symbol + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 });

  Chart.defaults.font.family = '"Plus Jakarta Sans", system-ui, sans-serif';
  Chart.defaults.color = "#64748b";

  const palette = ["#4f46e5", "#06b6d4", "#f59e0b", "#e11d48", "#10b981", "#8b5cf6",
                   "#f97316", "#0ea5e9", "#84cc16", "#64748b"];

  const catCanvas = document.getElementById("categoryChart");
  if (catCanvas && data.category.labels.length) {
    new Chart(catCanvas, {
      type: "doughnut",
      data: {
        labels: data.category.labels,
        datasets: [{ data: data.category.values, backgroundColor: palette, borderWidth: 3, borderColor: "#fff", hoverOffset: 6 }],
      },
      options: {
        maintainAspectRatio: false,
        cutout: "68%",
        plugins: {
          legend: { position: "right", labels: { usePointStyle: true, pointStyle: "circle", padding: 14, boxWidth: 8 } },
          tooltip: {
            callbacks: {
              label: (ctx) => {
                const total = ctx.dataset.data.reduce((a, b) => a + b, 0);
                const pct = total ? ((ctx.parsed / total) * 100).toFixed(1) : 0;
                return ` ${ctx.label}: ${money(ctx.parsed)} (${pct}%)`;
              },
            },
          },
        },
      },
    });
  }

  const trendCanvas = document.getElementById("trendChart");
  if (trendCanvas) {
    new Chart(trendCanvas, {
      type: "bar",
      data: {
        labels: data.trend.labels,
        datasets: [
          { label: "Income", data: data.trend.income, backgroundColor: "#10b981", borderRadius: 6, maxBarThickness: 28 },
          { label: "Expenses", data: data.trend.expense, backgroundColor: "#4f46e5", borderRadius: 6, maxBarThickness: 28 },
        ],
      },
      options: {
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { grid: { display: false } },
          y: { beginAtZero: true, grid: { color: "#eef2f7" }, ticks: { callback: (v) => money(v) } },
        },
        plugins: {
          legend: { position: "top", align: "end", labels: { usePointStyle: true, pointStyle: "rectRounded", boxWidth: 10 } },
          tooltip: { callbacks: { label: (ctx) => ` ${ctx.dataset.label}: ${money(ctx.parsed.y)}` } },
        },
      },
    });
  }
})();
