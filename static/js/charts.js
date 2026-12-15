window.DriftCharts = (function () {
  Chart.defaults.font.family = "'Inter', sans-serif";
  Chart.defaults.color = '#64748b';
  Chart.defaults.borderColor = 'rgba(229, 231, 235, 0.5)';

  const gradient = (ctx, color) => {
    const g = ctx.createLinearGradient(0, 0, 0, 260);
    g.addColorStop(0, color + '55');
    g.addColorStop(1, color + '00');
    return g;
  };

  function lineChart(canvas, { labels, data, color = '#4f46e5', label = '', threshold = null, yMin = null, yMax = null }) {
    const ctx = canvas.getContext('2d');
    const datasets = [{
      label,
      data,
      borderColor: color,
      backgroundColor: gradient(ctx, color),
      fill: true,
      tension: 0.35,
      pointRadius: 0,
      pointHoverRadius: 5,
      pointHoverBackgroundColor: color,
      borderWidth: 2.5,
    }];

    if (threshold !== null) {
      datasets.push({
        label: 'Порог',
        data: labels.map(() => threshold),
        borderColor: '#ef4444',
        borderDash: [6, 6],
        borderWidth: 1.5,
        pointRadius: 0,
        fill: false,
        tension: 0,
      });
    }

    return new Chart(ctx, {
      type: 'line',
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 900, easing: 'easeOutQuart' },
        plugins: {
          legend: { display: !!label, position: 'top', align: 'end',
                    labels: { usePointStyle: true, pointStyle: 'circle', boxWidth: 8 } },
          tooltip: { backgroundColor: '#0f172a', padding: 10, cornerRadius: 8 },
        },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 8, font: { size: 11 } } },
          y: { grid: { color: 'rgba(229, 231, 235, 0.5)' },
               min: yMin, max: yMax, ticks: { font: { size: 11 } } },
        },
      },
    });
  }

  function barChart(canvas, { labels, data, color = '#4f46e5', label = '' }) {
    return new Chart(canvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels,
        datasets: [{
          label,
          data,
          backgroundColor: (ctx) => {
            const g = ctx.chart.ctx.createLinearGradient(0, 0, 0, 300);
            g.addColorStop(0, color);
            g.addColorStop(1, color + '88');
            return g;
          },
          borderRadius: 8,
          borderSkipped: false,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 900, easing: 'easeOutQuart' },
        plugins: {
          legend: { display: false },
          tooltip: { backgroundColor: '#0f172a', cornerRadius: 8, padding: 10 },
        },
        scales: {
          x: { grid: { display: false } },
          y: { grid: { color: 'rgba(229, 231, 235, 0.5)' }, beginAtZero: true },
        },
      },
    });
  }

  function doughnut(canvas, { labels, data, colors }) {
    return new Chart(canvas.getContext('2d'), {
      type: 'doughnut',
      data: {
        labels,
        datasets: [{
          data,
          backgroundColor: colors || ['#4f46e5', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6'],
          borderWidth: 0,
          hoverOffset: 8,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '68%',
        animation: { animateRotate: true, duration: 900 },
        plugins: {
          legend: {
            position: 'bottom',
            labels: { usePointStyle: true, pointStyle: 'circle', boxWidth: 8, padding: 14 },
          },
          tooltip: { backgroundColor: '#0f172a', cornerRadius: 8, padding: 10 },
        },
      },
    });
  }

  function sparkline(canvas, { data, color = '#4f46e5' }) {
    return new Chart(canvas.getContext('2d'), {
      type: 'line',
      data: {
        labels: data.map((_, i) => i),
        datasets: [{
          data,
          borderColor: color,
          backgroundColor: gradient(canvas.getContext('2d'), color),
          fill: true,
          tension: 0.4,
          pointRadius: 0,
          borderWidth: 2,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 800 },
        plugins: { legend: { display: false }, tooltip: { enabled: false } },
        scales: { x: { display: false }, y: { display: false } },
      },
    });
  }

  return { lineChart, barChart, doughnut, sparkline };
})();