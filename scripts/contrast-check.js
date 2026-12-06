(() => {
  const parse = c => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p[3] ?? 1]; };
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const blend = (top, bot) => { const a = top[3]; return [top[0] * a + bot[0] * (1 - a), top[1] * a + bot[1] * (1 - a), top[2] * a + bot[2] * (1 - a), 1]; };
  function bgOf(el) {
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      const cs = getComputedStyle(e); const c = parse(cs.backgroundColor);
      if (cs.backgroundImage !== 'none' && !cs.backgroundImage.includes('url')) return null; // gradient: skip
      if (c && c[3] > 0) { layers.push(c); if (c[3] >= 1) break; }
    }
    let base = [255, 255, 255, 1];
    for (let i = layers.length - 1; i >= 0; i--) base = blend(layers[i], base);
    return base;
  }
  const out = [];
  const seen = new Set();
  const all = document.querySelectorAll('body *');
  for (const el of all) {
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) || (el.tagName === 'INPUT' && el.value && !['checkbox','radio','hidden'].includes(el.type)) || (el.tagName==='INPUT' && el.placeholder && !el.value);
    if (!own) continue;
    const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || +cs.opacity === 0 || el.closest('[aria-hidden="true"]')) continue;
    if (el.classList.contains('brand-period') || el.classList.contains('pick-required') || el.closest('.hp-field')) continue;
    let fg = parse(el.tagName === 'INPUT' && !el.value ? getComputedStyle(el, '::placeholder').color : cs.color); if (!fg) continue;
    let op = 1; for (let e = el; e; e = e.parentElement) op *= +getComputedStyle(e).opacity;
    const bg = bgOf(el); if (!bg) continue;
    fg = blend([fg[0], fg[1], fg[2], fg[3] * op], bg);
    const L1 = lum(fg), L2 = lum(bg); const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const size = parseFloat(cs.fontSize), bold = +cs.fontWeight >= 700;
    const need = (size >= 24 || (size >= 18.6 && bold)) ? 3 : 4.5;
    if (el.disabled || el.closest('[disabled],[aria-disabled="true"]')) continue;
    if (ratio < need) {
      const text = (el.value || el.placeholder || el.textContent).trim().slice(0, 40);
      const cls = (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).join('.') : '') ;
      const key = el.tagName + cls + text;
      if (seen.has(key)) continue; seen.add(key);
      out.push(`${ratio.toFixed(2)} ${el.tagName.toLowerCase()}${cls} parent=${el.parentElement?.className||''} "${text}" fg=${cs.color} bg=rgb(${bg.slice(0,3).map(Math.round)})`);
    }
  }
  return out.slice(0, 60).join('\n') || 'OK';
})()
