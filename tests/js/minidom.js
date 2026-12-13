// DOM minimo para probar en Node (no es un navegador): árbol, clases, dataset, innerHTML bien formado, querySelector simple.
class Nodo {
  constructor(tag, doc) { this.tagName = String(tag).toUpperCase(); this.ownerDocument = doc; this.children = []; this.parentNode = null; this.attrs = {}; this._t = ''; this.listeners = {};
    this.style = { setProperty: (k, v) => { this.style[k] = v; }, removeProperty: (k) => { delete this.style[k]; } }; this.dataset = {}; this.scrollTop = 0; this.clientHeight = 400; this.scrollHeight = 0;
    const self = this; this.classList = { _s: new Set(), add(...c) { c.forEach((x) => this._s.add(x)); self._cl(); }, remove(...c) { c.forEach((x) => this._s.delete(x)); self._cl(); },
      contains(c) { return this._s.has(c); }, toggle(c, f) { const on = f === undefined ? !this._s.has(c) : f; on ? this._s.add(c) : this._s.delete(c); self._cl(); return on; } }; }
  _cl() { this.attrs.class = [...this.classList._s].join(' '); }
  get className() { return this.attrs.class || ''; } set className(v) { this.classList._s = new Set(String(v).split(/\s+/).filter(Boolean)); this._cl(); }
  get id() { return this.attrs.id || ''; } set id(v) { this.attrs.id = v; }
  get childNodes() { return this.children; } get firstChild() { return this.children[0] || null; } get lastChild() { return this.children[this.children.length - 1] || null; }
  get nextSibling() { const p = this.parentNode; return p ? p.children[p.children.indexOf(this) + 1] || null : null; }
  get previousSibling() { const p = this.parentNode; return p ? p.children[p.children.indexOf(this) - 1] || null : null; }
  get firstElementChild() { return this.firstChild; } get lastElementChild() { return this.lastChild; } get rows() { return this.querySelectorAll('tr'); } get cells() { return this.children; }
  get hidden() { return !!this._h; } set hidden(v) { this._h = v; }
  appendChild(n) { if (n.parentNode) n.parentNode.removeChild(n); n.parentNode = this; this.children.push(n); return n; }
  append(...ns) { ns.forEach((n) => this.appendChild(typeof n === 'string' ? Object.assign(new Nodo('#text', this.ownerDocument), { _t: n }) : n)); }
  insertBefore(n, ref) { if (!ref) return this.appendChild(n); if (n.parentNode) n.parentNode.removeChild(n); const i = this.children.indexOf(ref); n.parentNode = this; this.children.splice(i, 0, n); return n; }
  removeChild(n) { const i = this.children.indexOf(n); if (i >= 0) this.children.splice(i, 1); n.parentNode = null; return n; }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  replaceChildren(...ns) { this.children = []; ns.forEach((n) => this.appendChild(n)); }
  get textContent() { return this.tagName === '#TEXT' ? this._t : this._t + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this.children.forEach((c) => { c.parentNode = null; }); this.children = []; this._t = String(v); }
  get innerText() { return this.textContent; } set innerText(v) { this.textContent = v; }
  setAttribute(k, v) { if (k === 'class') this.className = v; else if (k.startsWith('data-')) this.dataset[k.slice(5).replace(/-(\w)/g, (_, c) => c.toUpperCase())] = String(v); else this.attrs[k] = String(v); }
  getAttribute(k) { if (k === 'class') return this.className; return k in this.attrs ? this.attrs[k] : null; } removeAttribute(k) { delete this.attrs[k]; }
  hasAttribute(k) { return k in this.attrs; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); } removeEventListener() {}
  getBoundingClientRect() { return { left: 0, top: 0, width: 400, height: 18, right: 400, bottom: 18 }; }
  focus() {} blur() {} scrollIntoView() {} closest(s) { let n = this; while (n) { if (n.matches && n.matches(s)) return n; n = n.parentNode; } return null; }
  set innerHTML(h) { this.children.forEach((c) => { c.parentNode = null; }); this.children = []; this._t = ''; parse(h, this); }
  get innerHTML() { return this.children.map((c) => (c.tagName === '#TEXT' ? c._t : '<' + c.tagName.toLowerCase() + '>' + c.innerHTML + '</' + c.tagName.toLowerCase() + '>')).join(''); }
  matches(sel) { return sel.split(',').some((s) => simple(this, s.trim())); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  querySelectorAll(sel) { const out = []; const alts = sel.split(',').map((s) => s.trim().split(/\s+/)); const rec = (n, anc) => { n.children.forEach((c) => { if (alts.some((a) => casa(c, a))) out.push(c); rec(c); }); }; rec(this); return out; }
}
function simple(n, s) {
  if (!s) return false; const m = s.match(/^([a-z0-9]+)?((?:[#.][\w-]+)*)((?:\[[^\]]+\])*)$/i); if (!m) return false;
  if (m[1] && n.tagName !== m[1].toUpperCase()) return false;
  for (const t of (m[2].match(/[#.][\w-]+/g) || [])) { if (t[0] === '#' ? n.id !== t.slice(1) : !n.classList.contains(t.slice(1))) return false; }
  for (const a of (m[3].match(/\[[^\]]+\]/g) || [])) { const [k, v] = a.slice(1, -1).split('='); if (v === undefined ? !n.hasAttribute(k) : n.getAttribute(k) !== v.replace(/['"]/g, '')) return false; }
  return true;
}
function casa(n, partes) { // descendientes: la última parte casa con n y las anteriores con ancestros en orden
  if (!simple(n, partes[partes.length - 1])) return false; let i = partes.length - 2, a = n.parentNode;
  while (i >= 0 && a) { if (simple(a, partes[i])) i--; a = a.parentNode; } return i < 0;
}
function parse(h, raiz) {
  const re = /<(\/?)([a-z0-9]+)((?:\s+[^>]*?)?)(\/?)>|([^<]+)/gi; let m; const pila = [raiz];
  while ((m = re.exec(h))) {
    const cur = pila[pila.length - 1];
    if (m[5] !== undefined) { cur.appendChild(Object.assign(new Nodo('#text', raiz.ownerDocument), { _t: m[5].replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'") })); continue; }
    if (m[1]) { pila.pop(); continue; }
    const n = new Nodo(m[2], raiz.ownerDocument); (m[3].match(/([\w:-]+)(?:="([^"]*)")?/g) || []).forEach((a) => { const [k, v] = a.split('='); n.setAttribute(k, v === undefined ? '' : v.replace(/^"|"$/g, '')); });
    cur.appendChild(n); if (!m[4] && !/^(br|img|input|hr)$/i.test(m[2])) pila.push(n);
  }
}
function creaDocumento() {
  const doc = { listeners: {}, hidden: false, createElement: (t) => new Nodo(t, doc), createTextNode: (t) => Object.assign(new Nodo('#text', doc), { _t: String(t) }), addEventListener(t, f) { (doc.listeners[t] = doc.listeners[t] || []).push(f); }, removeEventListener() {},
    dispatchEvent(e) { (doc.listeners[e.type] || []).forEach((f) => f(e)); return true; }, createDocumentFragment: () => new Nodo('#frag', doc) };
  doc.body = new Nodo('body', doc); doc.documentElement = doc.body;
  doc.getElementById = (id) => { let r = null; const rec = (n) => { n.children.forEach((c) => { if (!r && c.id === id) r = c; if (!r) rec(c); }); }; rec(doc.body); return r; };
  doc.querySelector = (s) => doc.body.querySelector(s); doc.querySelectorAll = (s) => doc.body.querySelectorAll(s);
  return doc;
}
module.exports = { creaDocumento, Nodo };
