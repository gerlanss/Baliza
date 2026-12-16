// All motion is tied to the scene timeline, including the reveal of each phase.
function drawCost(scene, tl, d) {
  const A = [0.33179135, 0.55394595, 0.735143, 1.40114655];
  const B = [0.32789685, 0.4845248, 0.61665285, 0.78735445];
  const violet = '#afaaff', mint = '#53e4c1', white = '#f0f4ff';
  const muted = '#a0b2cd', grid = '#293851', ink = '#0a1020';
  const mono = 'Consolas, monospace', sans = 'Segoe UI, sans-serif';
  const x = [240, 578, 916, 1254];
  const y = v => 802 - v * 310;
  const money = (v, digits = 2) => '$' + v.toFixed(digits);
  const lower = (100 * (A[3] - B[3]) / A[3]).toFixed(1) + '% lower';
  const phase = ['Open clinic', 'Expand', 'Change rules', 'Handoff'];
  const starts = [0.025, 0.174, 0.254, 0.333];
  const ends = [0.054, 0.235, 0.315, 0.448];

  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 1920 1080');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'Cumulative development costs in US dollars, excluding image generation. ' +
    phase.map((name, i) => name + ', A ' + A[i] + ', B ' + B[i]).join('. ') + '.');
  svg.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none;font-variant-numeric:tabular-nums';
  scene.appendChild(svg);

  function node(parent, tag, attrs = {}) {
    const el = document.createElementNS(svg.namespaceURI, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    parent.appendChild(el);
    return el;
  }
  function text(g, px, py, label, size, fill = white, weight = 500, anchor = 'start', font = sans, spacing = 0) {
    const el = node(g, 'text', {
      x: px, y: py, fill, 'font-family': font, 'font-size': size, 'font-weight': weight,
      'text-anchor': anchor, 'letter-spacing': spacing
    });
    el.textContent = label;
    return el;
  }
  function path(g, shape, color, width = 1) {
    return node(g, 'path', {d: shape, fill: 'none', stroke: color, 'stroke-width': width});
  }
  function dot(g, cx, cy, color, r) {
    return node(g, 'circle', {cx, cy, r, fill: color, stroke: ink, 'stroke-width': 3});
  }
  function reveal(g, at, duration = 0.033) {
    tl.fromTo(g, {opacity: 0}, {opacity: 1, duration: duration * d, ease: 'power1.out'}, at * d);
  }
  function trace(el, length, start, end) {
    el.setAttribute('stroke-dasharray', length + ' ' + length);
    tl.fromTo(el, {strokeDashoffset: length}, {
      strokeDashoffset: 0, duration: (end - start) * d, ease: 'power1.inOut'
    }, start * d);
  }

  const frame = node(svg, 'g');
  text(frame, 82, 201, 'Cumulative development cost', 75, white, 620, 'start', sans, -2.7);
  text(frame, 1838, 192, 'USD  /  Image generation excluded', 25, muted, 400, 'end', mono);
  path(frame, 'M82 249H1838 M1392 303V922', grid, 2);
  for (let step = 0; step <= 5; step++) {
    const v = step * 0.30;
    path(frame, 'M192 ' + y(v) + 'H1344', step ? grid : '#546580', step ? 1.5 : 2);
    text(frame, 168, y(v) + 8, money(v), 24, muted, 400, 'end', mono);
  }
  x.forEach((px, i) => {
    const guide = path(frame, 'M' + px + ' 337V802', grid, 1.5);
    guide.setAttribute('stroke-dasharray', '4 8');
    text(frame, px, 853, '0' + (i + 1), 22, muted, 400, 'middle', mono, 2);
    text(frame, px, 896, phase[i], 30, white, 550, 'middle');
  });
  reveal(frame, 0, 0.04);

  const handoff = node(svg, 'g');
  node(handoff, 'rect', {x: 1138, y: 306, width: 206, height: 502, rx: 15, fill: violet, opacity: .065});
  path(handoff, 'M1206 919H1302', violet, 3);
  reveal(handoff, starts[3], 0.06);

  // Draw straight segments between observations. The shaded area follows the two series.
  const areas = node(svg, 'g'), lines = node(svg, 'g'), markers = node(svg, 'g');
  for (let i = 1; i < x.length; i++) {
    const prev = i - 1;
    const point = (values, j) => x[j] + ',' + y(values[j]);
    const band = node(areas, 'g');
    node(band, 'polygon', {points: [point(A, prev), point(A, i), point(B, i), point(B, prev)].join(' '),
                           fill: '#91c2ff', opacity: .095});
    reveal(band, ends[i] - .005);
    for (const [series, color] of [[A, violet], [B, mint]]) {
      const segment = path(lines, 'M' + point(series, prev) + 'L' + point(series, i), color, 6);
      const length = Math.hypot(x[i] - x[prev], y(series[i]) - y(series[prev]));
      trace(segment, Math.ceil(length) + 2, starts[i], ends[i]);
    }
  }
  x.forEach((px, i) => {
    const group = node(markers, 'g');
    // At the first save the two values differ by barely one pixel at this scale.
    // Two concentric points make the overlap visible without exaggerating the gap.
    dot(group, px, y(A[i]), violet, i ? 12 : 17);
    dot(group, px, y(B[i]), mint, i ? 12 : 9);
    text(group, px, y(A[i]) - 28, money(A[i], i === 3 ? 2 : 3), 29, violet, 600, 'middle', mono);
    text(group, px, y(B[i]) + 47, money(B[i], i === 3 ? 2 : 3), 29, mint, 600, 'middle', mono);
    reveal(group, ends[i] - .012);
  });

  // The first annotation and the final bracket share the same scale as the plot.
  const first = node(svg, 'g');
  text(first, 240, 476, 'Less than 1¢ apart', 32, white, 600);
  path(first, 'M240 632V506H517', '#7f93b4', 2);
  reveal(first, .072);
  tl.to(first, {opacity: 0, duration: .042 * d}, .275 * d);
  const bracket = node(svg, 'g');
  const top = y(A[3]), bottom = y(B[3]), middle = (top + bottom) / 2;
  path(bracket, 'M1282 ' + top + 'H1315V' + bottom + 'H1282', '#a4b7d5', 2.5);
  node(bracket, 'rect', {x: 1197, y: middle - 27, width: 147, height: 54, rx: 11, fill: '#22324b'});
  text(bracket, 1270, middle + 9, money(A[3] - B[3]) + ' gap', 25, white, 600, 'middle', mono);
  reveal(bracket, .462);

  const side = node(svg, 'g');
  [[violet, 'A', 'Without Baliza', 367], [mint, 'B', 'With Baliza', 596]].forEach(([color, letter, name, py]) => {
    node(side, 'rect', {x: 1453, y: py, width: 44, height: 44, rx: 10, fill: color});
    text(side, 1475, py + 32, letter, 28, ink, 700, 'middle');
    text(side, 1515, py + 32, name, 32, color, 600);
  });
  path(side, 'M1453 555H1838', grid, 2);
  reveal(side, .02);
  ends.forEach((at, i) => {
    const summary = node(svg, 'g');
    text(summary, 1453, 320, i < 3 ? 'AFTER PHASE 0' + (i + 1) : 'ESTIMATED TOTALS', 22, muted, 400, 'start', mono, 2);
    text(summary, 1450, 510, money(A[i], i < 3 ? 3 : 2), 86, white, 620, 'start', sans, -3);
    text(summary, 1450, 739, money(B[i], i < 3 ? 3 : 2), 86, white, 620, 'start', sans, -3);
    reveal(summary, at, .02);
    if (i < 3) tl.to(summary, {opacity: 0, duration: .015 * d}, (ends[i + 1] - .015) * d);
  });
  const result = node(svg, 'g');
  path(result, 'M1453 788H1838', mint, 3);
  text(result, 1451, 859, lower, 56, mint, 650, 'start', sans, -1.7);
  text(result, 1453, 905, 'With Baliza in this run', 28, white, 450);
  reveal(result, .77, .045);
}
