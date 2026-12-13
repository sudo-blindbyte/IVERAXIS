type Pt = [number, number, number];
const TW = 600, TH = 288;

function capsule(g: CanvasRenderingContext2D, a: Pt, b: Pt) {
  const [x1, y1, r1] = a, [x2, y2, r2] = b;
  const d = Math.hypot(x2 - x1, y2 - y1), t = Math.atan2(y2 - y1, x2 - x1);
  const o = Math.acos(Math.max(-1, Math.min(1, (r1 - r2) / d)));
  g.beginPath(); g.arc(x1, y1, r1, t + o, t - o + Math.PI * 2); g.arc(x2, y2, r2, t - o, t + o); g.closePath(); g.fill();
}
// three passes (edge, mid, lit top) so dot size shows volume
function limb(g: CanvasRenderingContext2D, pts: Pt[]) {
  ([['#303030', 1, 0], ['#686868', .68, -.2], ['#a4a4a4', .3, -.42]] as const).forEach(([c, k, dy]) => {
    g.fillStyle = c;
    const f = (p: Pt): Pt => [p[0], p[1] + p[2] * dy, p[2] * k];
    for (let i = 0; i < pts.length - 1; i++) capsule(g, f(pts[i]), f(pts[i + 1]));
  });
}

const ARM: Pt[] = [[-60, 232, 92], [150, 222, 70], [300, 200, 50], [420, 196, 66], [490, 200, 60]];
const POSES: Record<string, Pt[][]> = {
  LA: [[[470,235,26],[515,305,18],[520,375,11]],[[480,222,30],[585,278,22],[622,350,15],[612,405,10]],[[500,200,32],[655,228,23],[722,298,16],[726,362,11]],[[380,225,44],[448,312,27],[525,372,13]],[[450,180,40],[540,166,32],[670,168,23],[800,190,19],[945,214,11]]],
  RA: [[[470,235,26],[540,310,18],[565,378,11]],[[480,222,30],[600,270,22],[675,330,15],[700,392,10]],[[500,200,32],[665,215,23],[765,265,16],[805,330,11]],[[380,225,44],[470,305,27],[570,345,13]],[[450,180,40],[545,160,32],[680,158,23],[810,185,18],[940,232,11]]],
  LB: [[[460,230,28],[580,318,20],[675,370,14],[748,402,10]],[[480,220,31],[650,262,22],[785,295,16],[895,318,11]],[[490,195,33],[690,184,23],[835,190,17],[970,204,11]],[[380,225,44],[455,330,28],[560,392,18],[652,420,11]],[[470,175,36],[640,132,25],[800,112,18],[935,108,11]]],
  RB: [[[470,240,27],[590,320,19],[700,345,13],[775,318,10]],[[490,228,30],[640,285,21],[780,292,15],[860,250,10]],[[500,205,32],[670,230,22],[825,220,16],[920,172,11]],[[390,215,42],[455,130,26],[545,78,16],[630,70,10]],[[480,185,34],[640,170,24],[780,140,17],[865,80,11]]],
};

function tile(name: string) {
  const c = document.createElement('canvas'); c.width = TW; c.height = TH;
  const g = c.getContext('2d')!;
  if (name[0] === 'R') { g.translate(TW, 0); g.scale(-1, 1); }
  g.scale(TW / 1000, TH / 480);
  limb(g, ARM);
  POSES[name].forEach(p => limb(g, p.map(([x, y, r]) => [x, y, r * 1.18] as Pt)));
  return c;
}

const hash = (a: number, b: number) => { const v = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return v - Math.floor(v); };
const smooth = (a: number, b: number, x: number) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const mix = (t: number, on: number, off: number) => smooth(on, on + 1.6, t) * (1 - smooth(off, off + 1.6, t));

/** Draws the dot-matrix hands on `cv`. Returns a cleanup function. */
export function startHands(cv: HTMLCanvasElement, opts: { reduce: boolean }) {
  const ctx = cv.getContext('2d')!;
  const tiles = { LA: tile('LA'), RA: tile('RA'), LB: tile('LB'), RB: tile('RB') };
  const fA = document.createElement('canvas'), fB = document.createElement('canvas');
  const gA = fA.getContext('2d', { willReadFrequently: true })!, gB = fB.getContext('2d', { willReadFrequently: true })!;
  let W = 0, H = 0, step = 0, rowStep = 0, cols = 0, rows = 0, seeds = new Float32Array(0);
  let ink = '#111', mx = -999, my = -999, last = 0, visible = true, raf = 0, scrollFade = 1;

  const readInk = () => { ink = getComputedStyle(document.documentElement).getPropertyValue('--ink').trim() || '#111'; };

  function field(g: CanvasRenderingContext2D, L: HTMLCanvasElement, R: HTMLCanvasElement, t: number) {
    g.setTransform(1, 0, 0, 1, 0, 0); g.fillStyle = '#fff'; g.fillRect(0, 0, cols, rows);
    const tall = H > W, a = Math.PI * 2 * t / 20, hw = W * (tall ? .8 : .53), hh = hw * TH / TW, cy = H * (tall ? .66 : .56);
    ([[L, 0, true], [R, Math.PI, false]] as const).forEach(([img, ph, left]) => {
      const reach = (.035 * Math.sin(a + ph) + .012 * Math.sin(2 * a + 1.3 + ph)) * W;
      // hands pull apart as the page scrolls away from the hero
      const x = (left ? reach - W * .045 : W - hw + W * .045 - reach) + (left ? -1 : 1) * (1 - scrollFade) * W * .25;
      const px = left ? 0 : W, s = 1 + .07 * Math.sin(a + .9 + ph), rot = (left ? 1 : -1) * .045 * Math.sin(a + 2.1 + ph);
      g.setTransform(cols / W, 0, 0, rows / H, 0, 0);
      g.translate(px, cy); g.rotate(rot); g.scale(s, s); g.translate(-px, -cy);
      g.drawImage(img, x, cy - hh / 2, hw, hh);
    });
    return g.getImageData(0, 0, cols, rows).data;
  }

  function render(time: number) {
    last = time;
    const t = ((time % 20) + 20) % 20, tick = Math.floor(t * 7), tall = H > W;
    const A = field(gA, tiles.LA, tiles.RA, t), B = field(gB, tiles.LB, tiles.RB, t);
    const mL = mix(t, 6.2, 14.6), mR = mix(t, 2.4, 10.4), R = step * .46;
    ctx.clearRect(0, 0, W, H); ctx.fillStyle = ink; ctx.globalAlpha = scrollFade; ctx.beginPath();
    for (let j = 0; j < rows; j++) {
      const shift = hash(j, tick) > .965 ? Math.round((hash(tick, j) - .5) * 8) : 0, y = (j + .5) * rowStep;
      for (let i = 0; i < cols; i++) {
        const seed = seeds[j * cols + i], m = i < cols / 2 ? mL : mR, si = Math.max(0, Math.min(cols - 1, i - shift));
        let v = (1 - (seed < m ? B : A)[(j * cols + si) * 4] / 255 - .16) / .42;
        if (v <= 0) continue; v = Math.min(1, v);
        const front = Math.abs(seed - m);
        if (m > .001 && m < .999 && front < .12) { v *= front / .12; if (hash(i + tick, j) <= .4) v *= .3; }
        v *= .86 + .14 * Math.sin(t * 3.2 + seed * 40);
        const cx = Math.abs((i + .5) / cols - .5), x = (i + .5) * step;
        v *= smooth(tall ? .015 : .035, tall ? .06 : .11, cx);
        v *= smooth(.85, 1.25, Math.hypot(cx / (tall ? .5 : .2), (y / H - (tall ? .34 : .38)) / (tall ? .17 : .13)));
        const near = 1 - Math.hypot(x - mx, y - my) / 90;
        if (near > 0 && v > .1) v = Math.min(1, v + near * .7);
        const lv = v >= .87 ? 1 : v >= .65 ? .78 : v >= .39 ? .52 : v >= .13 ? .26 : 0;
        if (!lv) continue;
        const r = R * (lv === .26 ? .38 : lv);
        ctx.moveTo(x + r, y); ctx.arc(x, y, r, 0, 7);
      }
    }
    ctx.fill(); ctx.globalAlpha = 1;
  }

  function resize() {
    const d = Math.min(2, devicePixelRatio || 1); W = cv.clientWidth; H = cv.clientHeight;
    cv.width = W * d; cv.height = H * d; ctx.setTransform(d, 0, 0, d, 0, 0);
    step = Math.max(H > W ? 3.6 : 5, W / 205); rowStep = step * 2.05; cols = Math.ceil(W / step); rows = Math.ceil(H / rowStep);
    fA.width = fB.width = cols; fA.height = fB.height = rows;
    seeds = new Float32Array(cols * rows);
    for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) seeds[j * cols + i] = .55 * hash(i, j) + .45 * hash(j * 3.1, 7.7);
    render(last);
  }

  const t0 = performance.now();
  const loop = (now: number) => { if (visible) render((now - t0) / 1000); raf = requestAnimationFrame(loop); };
  const onMove = (e: PointerEvent) => { const b = cv.getBoundingClientRect(); mx = e.clientX - b.left; my = e.clientY - b.top; };
  const onLeave = () => { mx = my = -999; };
  const onScroll = () => { scrollFade = Math.max(0, 1 - scrollY / (H * .7)); if (opts.reduce) render(last); };
  const io = new IntersectionObserver(e => { visible = e[0].isIntersecting; });
  const mo = new MutationObserver(() => { readInk(); render(last); });
  const host = cv.parentElement!;

  readInk(); resize(); io.observe(cv);
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  addEventListener('resize', resize); addEventListener('scroll', onScroll, { passive: true });
  host.addEventListener('pointermove', onMove); host.addEventListener('pointerleave', onLeave);
  if (!opts.reduce) raf = requestAnimationFrame(loop);

  return () => {
    cancelAnimationFrame(raf); io.disconnect(); mo.disconnect();
    removeEventListener('resize', resize); removeEventListener('scroll', onScroll);
    host.removeEventListener('pointermove', onMove); host.removeEventListener('pointerleave', onLeave);
  };
}
