'use strict';
/* Crux UI. Plain JavaScript, no build step. Talks to the local API in CONTRACT.md section 8.
   On the public website (built by site/build.py, <html data-mode="static">) there is no server: pages read
   static JSON, and running tests, hints and solutions need Crux on the learner's own computer. */

const app = document.getElementById('app');
const STATIC = document.documentElement.dataset.mode === 'static';
const REPO = 'https://github.com/curiousvolt/crux';

/* ---------- small helpers ---------- */

const ESC = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ESC[c]);
const enc = encodeURIComponent;
const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many);
/* A long folder path, shortened in the middle so its end, the folder's own name, always shows. */
const shortPath = (p, max) => {
  p = String(p || '');
  max = max || 44;
  if (p.length <= max) return p;
  const tail = p.slice(-(max - 6));
  const cut = tail.search(/[\\/]/);
  return p.slice(0, 3) + '…' + (cut >= 0 ? tail.slice(cut) : tail);
};
const pathHtml = (p, max) => '<div class="codeline"><span class="label">Your code</span><span class="pathrow"><code title="' + esc(p) + '">' +
  esc(shortPath(p, max)) + '</code><button type="button" class="copy inline" data-copy="' + esc(p) + '" aria-label="Copy path" title="Copy path">' + I.copy + '</button></span></div>';
const reduceMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const store = {
  get(k) { try { return localStorage.getItem('crux:' + k) || ''; } catch (e) { return ''; } },
  set(k, v) { try { localStorage.setItem('crux:' + k, v); } catch (e) { /* storage may be blocked */ } }
};

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function api(path, body) {
  if (STATIC) {
    if (body !== undefined) throw new ApiError('Install Crux to run tests on your own computer.', 400);
    let res;
    try { res = await fetch('api' + path + '.json'); } catch (e) { throw new ApiError('The page could not be loaded. Check your connection.', 500); }
    if (!res.ok) throw new ApiError(res.status === 404 ? 'There is no such page.' : 'The page could not be loaded.', res.status);
    return res.json();
  }
  const opts = body === undefined ? {} : {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body)
  };
  let res;
  try {
    res = await fetch('/api' + path, opts);
  } catch (e) {
    throw new ApiError('The Crux server cannot be reached.', 0);
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* not JSON */ }
  if (!res.ok) {
    throw new ApiError((data && data.error) || 'The server answered with code ' + res.status + '.', res.status);
  }
  return data;
}

/* ---------- Markdown subset (CONTRACT section 9) ----------
   All text is escaped first. Only http and https links are made. */

function inline(text) {
  return String(text).split(/(`[^`]+`)/).map((part, i) => {
    if (i % 2) return '<code>' + esc(part.slice(1, -1)) + '</code>';
    let s = esc(part);
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (all, label, url) =>
      /^https?:\/\//i.test(url)
        ? '<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + label + '</a>'
        : all);
    return s;
  }).join('');
}

function tableCells(line) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim());
}

function markdown(src) {
  const lines = String(src).replace(/\r\n?/g, '\n').split('\n');
  const out = [];
  let i = 0;
  const special = l => /^```/.test(l) || /^#{1,3}\s/.test(l) || /^\s*([-*]|\d+\.)\s+/.test(l) || /^\s*\|/.test(l);
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if (!line.trim()) { i++; continue; }
    if (/^```/.test(line)) {
      const buf = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push('<pre><code>' + esc(buf.join('\n')) + '</code></pre>');
    } else if ((m = /^(#{1,3})\s+(.*)$/.exec(line))) {
      out.push(m[1].length === 3 ? '<h3>' + inline(m[2]) + '</h3>' : '<h2>' + inline(m[2]) + '</h2>');
      i++;
    } else if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const head = tableCells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(tableCells(lines[i++]));
      out.push('<div class="scroll"><table><thead><tr>' + head.map(c => '<th>' + inline(c) + '</th>').join('') +
        '</tr></thead><tbody>' + rows.map(r => '<tr>' + r.map(c => '<td>' + inline(c) + '</td>').join('') + '</tr>').join('') +
        '</tbody></table></div>');
    } else if ((m = /^\s*([-*]|\d+\.)\s+/.exec(line))) {
      const ordered = /\d/.test(m[1]);
      const items = [];
      while (i < lines.length && (m = /^\s*([-*]|\d+\.)\s+(.*)$/.exec(lines[i])) && /\d/.test(m[1]) === ordered) {
        items.push(m[2]);
        i++;
        while (i < lines.length && lines[i].trim() && /^\s{2,}\S/.test(lines[i]) && !special(lines[i])) {
          items[items.length - 1] += ' ' + lines[i++].trim();
        }
      }
      const tag = ordered ? 'ol' : 'ul';
      out.push('<' + tag + '>' + items.map(t => '<li>' + inline(t) + '</li>').join('') + '</' + tag + '>');
    } else {
      const buf = [line.trim()];
      i++;
      while (i < lines.length && lines[i].trim() && !special(lines[i])) buf.push(lines[i++].trim());
      out.push('<p>' + inline(buf.join(' ')) + '</p>');
    }
  }
  return out.join('\n');
}

/* Split a lesson at "## Your task" and pull out "## Explain it back". */
function splitLesson(src) {
  const lines = String(src).replace(/\r\n?/g, '\n').split('\n');
  let fence = false, task = -1, explain = -1, explainEnd = lines.length;
  lines.forEach((l, i) => {
    if (/^```/.test(l)) { fence = !fence; return; }
    if (fence) return;
    const m = /^##\s+(.+?)\s*$/.exec(l);
    if (!m) return;
    if (explain >= 0 && explainEnd === lines.length) explainEnd = i;
    const t = m[1].toLowerCase();
    if (t === 'your task' && task < 0) task = i;
    if (t === 'explain it back' && explain < 0) explain = i;
  });
  const explainText = explain >= 0 ? lines.slice(explain + 1, explainEnd).join('\n').trim() : '';
  const rest = explain >= 0 ? lines.slice(0, explain).concat(lines.slice(explainEnd)) : lines;
  if (explain >= 0 && task > explain) task -= (explainEnd - explain);
  const join = ls => ls.join('\n').trim();
  return task >= 0
    ? {before: join(rest.slice(0, task)), after: join(rest.slice(task)), explain: explainText}
    : {before: '', after: join(rest), explain: explainText};
}

/* ---------- shared pieces ---------- */

const ICON_PATHS = {
  compression: '<path d="M5 5h22M8 11h16M12 16h8M8 21h16M5 27h22"/>',
  'agent-energy': '<path d="M5 27h22M8 27v-7M13.3 27v-12M18.7 27v-9M24 27V5"/>',
  'msg-bus': '<circle cx="6" cy="16" r="3"/><circle cx="26" cy="7" r="3"/><circle cx="26" cy="16" r="3"/><circle cx="26" cy="25" r="3"/><path d="M9 16h14M9 15l14-7M9 17l14 7"/>',
  'llm-engine': '<rect x="9" y="9" width="14" height="14" rx="2"/><path d="M13 9V4M19 9V4M13 28v-5M19 28v-5M9 13H4M9 19H4M28 13h-5M28 19h-5M13 16h6"/>',
  'crash-db': '<ellipse cx="16" cy="8" rx="9" ry="3.5"/><path d="M7 8v8c0 1.9 4 3.5 9 3.5s9-1.6 9-3.5V8M7 16v8c0 1.9 4 3.5 9 3.5s9-1.6 9-3.5v-8"/>'
};
const ICON_DEFAULT = '<path d="M4 10l12-6 12 6-12 6zM4 16l12 6 12-6M4 22l12 6 12-6"/>';
const icon = (slug, size) =>
  '<svg width="' + size + '" height="' + size + '" viewBox="0 0 32 32" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">' +
  (ICON_PATHS[slug] || ICON_DEFAULT) + '</svg>';
const tile = (slug, cls) => '<span class="tile ' + (cls || '') + '">' + icon(slug, cls === 'lg' ? 28 : 22) + '</span>';

const SVG = (d, size) => '<svg width="' + (size || 16) + '" height="' + (size || 16) + '" viewBox="0 0 16 16" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + d + '</svg>';
const I = {
  arrow: SVG('<path d="M3 8h10M9 4l4 4-4 4"/>'),
  back: SVG('<path d="M13 8H3M7 4L3 8l4 4"/>'),
  check: SVG('<path d="M3.5 8.5l3 3 6-7"/>', 12),
  lock: SVG('<rect x="3.5" y="7" width="9" height="6.5" rx="1.5"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"/>', 12),
  info: SVG('<circle cx="8" cy="8" r="6.2"/><path d="M8 7.2v3.6M8 5.1v.1"/>'),
  folder: SVG('<path d="M2 4.5A1.5 1.5 0 0 1 3.5 3h3l1.5 1.5h4.5A1.5 1.5 0 0 1 14 6v5.5a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 11.5z"/>'),
  code: SVG('<path d="M6 4L2 8l4 4M10 4l4 4-4 4"/>'),
  play: SVG('<path d="M5 3.5v9l7-4.5z" fill="currentColor"/>'),
  copy: SVG('<rect x="5.5" y="5.5" width="8" height="8" rx="1.6"/><path d="M10.5 3.2V3A1.5 1.5 0 0 0 9 1.5H4A1.5 1.5 0 0 0 2.5 3v5A1.5 1.5 0 0 0 4 9.5h.3"/>', 14),
  copied: SVG('<path d="M3 8.5l3.2 3.2L13 4.8"/>', 14),
  future: SVG('<path d="M8 1.8l1.6 4.6 4.6 1.6-4.6 1.6L8 14.2l-1.6-4.6L1.8 8l4.6-1.6z"/>', 12)
};

/* The idea titles of a course's future scope: its ## headings. */
const futureIdeas = md => String(md || '').split('\n').filter(l => /^##\s/.test(l)).map(l => l.replace(/^##\s+/, '').trim());
const futureHref = slug => '#/c/' + enc(slug) + '/future';

/* The marker in front of a stage: passed, up next, open to read, or locked. */
const mark = status => '<span class="mark ' + esc(status) + '" aria-hidden="true">' +
  (status === 'passed' ? I.check : status === 'locked' ? I.lock : '') + '</span>';

const STATUS_TEXT = {passed: 'Passed', current: 'Up next', locked: 'Locked', open: 'Open to read'};
const statusOf = s => STATUS_TEXT[s] || s;

/* Stages grouped by the course's parts; one group with no title when the course has none. */
function groups(course) {
  const stages = course.stages || [];
  const parts = (course.parts || []).slice().sort((a, b) => a.from - b.from);
  if (!parts.length) return [{title: '', stages}];
  return parts.map((p, i) => ({
    title: p.title,
    stages: stages.filter(s => s.n >= p.from && (i + 1 >= parts.length || s.n < parts[i + 1].from))
  })).filter(g => g.stages.length);
}
const partOf = (course, n) => {
  const g = groups(course).find(gr => gr.stages.some(s => s.n === n));
  return g ? g.title : '';
};

/* A command with a Copy button. The click is handled once, for the whole page, further down. */
const cmdHtml = text =>
  '<div class="cmd"><pre><code>' + esc(text) + '</code></pre>' +
  '<button type="button" class="copy" data-copy="' + esc(text) + '" aria-label="Copy" title="Copy">' + I.copy + '</button></div>';

const installHtml = slug =>
  '<p>Paste this into a terminal. It downloads only this course, sets up your code folder and opens the course in your browser.</p>' +
  cmdHtml('git clone --filter=blob:none --sparse ' + REPO + '\ncd crux\ngit sparse-checkout set cli ui courses/' + slug +
    '\npython cli/crux.py start ' + slug) +
  '<p class="dim small">Needs Python 3.14 and Git' + (slug === 'msg-bus' || slug === 'llm-engine' ? ', and g++ (on Windows, from MSYS2)' : '') +
  '. Next time, from the crux folder, only the last line. New here? Read the <a href="#/guide">guide</a>.</p>';

const againHtml = slug =>
  '<p>Tests run on your own computer. Set up once with the four lines on the <a href="#/c/' + enc(slug) + '">course page</a>, then from the crux folder:</p>' +
  cmdHtml('python cli/crux.py start ' + slug) + '<p class="dim small">New here? Read the <a href="#/guide">guide</a>.</p>';

function setBars(root) {
  root.querySelectorAll('[data-w]').forEach(el => { el.style.width = el.dataset.w + '%'; });
  root.querySelectorAll('[data-i]').forEach(el => { el.style.setProperty('--i', el.dataset.i); });
}

function setTitle(text) { document.title = text ? text + ' · Crux' : 'Crux'; }

function setNav(which) {
  document.getElementById('nav-courses').classList.toggle('on', which === 'courses');
  document.getElementById('nav-guide').classList.toggle('on', which === 'guide');
}

function show(html, focus) {
  app.innerHTML = html;
  setBars(app);
  const h = app.querySelector('h1');
  if (h) { h.tabIndex = -1; if (focus !== false) h.focus({preventScroll: true}); }
  window.scrollTo(0, 0);
}

function offlineView() {
  show('<div class="wrap narrow"><h1 class="page-title">Cannot reach the Crux server</h1>' +
    '<div class="notice err"><p>This page needs the Crux server on your computer, and it is not answering. Start it in a terminal, from the crux folder:</p>' +
    cmdHtml('python cli/crux.py serve') +
    '<p>Then press the button below.</p><p><button type="button" class="btn s" id="retry">Try again</button></p></div></div>');
  document.getElementById('retry').addEventListener('click', route);
}

function errorView(err, back) {
  show('<div class="wrap narrow"><h1 class="page-title">Something went wrong</h1><div class="notice err"><p>' + esc(err.message) + '</p>' +
    (back ? '<p><a href="' + back.href + '">' + esc(back.text) + '</a></p>' : '') + '</div></div>');
}

function handleError(err, back) {
  if (err.status === 0) offlineView(); else errorView(err, back);
}

/* ---------- catalogue ---------- */

async function catalogue() {
  const my = navId;
  setTitle('Courses');
  setNav('courses');
  let data;
  try { data = await api('/courses'); } catch (e) { if (my === navId) handleError(e); return; }
  if (my !== navId) return;
  const list = data.courses || [];
  const cards = list.map((c, i) => {
    const pct = c.stages_total ? Math.round(c.stages_passed * 100 / c.stages_total) : 0;
    const progressHtml = STATIC ? '' : c.stages_passed
      ? '<span class="mini"><span class="bar sm"><i data-w="' + pct + '"></i></span>' + c.stages_passed + '/' + c.stages_total + '</span>'
      : '<span>Not started</span>';
    return '<a class="card course" data-i="' + i + '" href="#/c/' + enc(c.slug) + '">' +
      '<div class="course-top">' + tile(c.slug) + '<span class="go" aria-hidden="true">' + I.arrow + '</span></div>' +
      '<h2>' + esc(c.title) + '</h2><p>' + esc(c.summary) + '</p>' +
      '<footer>' + (c.language ? '<span class="tag">' + esc(c.language) + '</span>' : '') +
      '<span>' + plural(c.stages_total, 'stage', 'stages') + '</span>' + progressHtml + '</footer></a>';
  }).join('');
  const how = STATIC ? '<section class="panel how"><h2>How it works</h2><ol>' +
    '<li><b>Pick a course</b><span>Read any lesson here first. Nothing to install to look around.</span></li>' +
    '<li><b>Paste four lines</b><span>Each course page has them. They download that course only and open it.</span></li>' +
    '<li><b>Build and test</b><span>Write the code in your own editor. The tests run on your computer.</span></li>' +
    '</ol></section>' : '';
  show('<div class="wrap"><div class="page-head"><h1 class="page-title">Courses</h1>' +
    '<p class="intro">Each course is one real project that you build yourself, stage by stage. The tests run on your computer, and many compare your work with a real tool such as zlib, SQLite or nats-server.</p></div>' +
    '<a class="banner" href="#/guide">' + I.info + '<span><b>New here?</b> The guide covers what to install, how a stage works and what to do when something goes wrong.</span><span class="go">' + I.arrow + '</span></a>' +
    (list.length ? '<div class="grid">' + cards + '</div>' : '<p class="dim">There are no courses here yet.</p>') + how + '</div>');
}

/* ---------- guide ---------- */

async function guidePage() {
  const my = navId;
  setTitle('Guide');
  setNav('guide');
  let data;
  try { data = await api('/guide'); } catch (e) { if (my === navId) handleError(e); return; }
  if (my !== navId) return;
  const md = data.guide || '';
  const heads = [];
  let fence = false;
  md.split('\n').forEach(l => {
    if (/^```/.test(l)) fence = !fence;
    else if (!fence && /^##\s/.test(l)) heads.push(l.replace(/^##\s+/, '').trim());
  });
  const slugOf = t => 'g-' + t.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const toc = heads.map(h => '<a href="#/guide" data-to="' + esc(slugOf(h)) + '">' + esc(h) + '</a>').join('');
  show('<div class="wrap guide"><aside class="guide-toc" aria-label="On this page"><p class="label">On this page</p>' + toc + '</aside>' +
    '<div class="guide-main"><h1 class="page-title">How Crux works</h1><p class="lead">Everything from what to install to what to do when you finish a course.</p>' +
    '<div class="md">' + (md ? markdown(md) : '<p class="dim">The guide is not written yet.</p>') + '</div></div></div>');
  app.querySelectorAll('.guide-main .md h2').forEach(h => { h.id = slugOf(h.textContent); });
  app.querySelectorAll('.guide-main .md pre').forEach(pre => {
    const text = pre.textContent;
    if (/^(git|python|cd) /m.test(text) && !/^crux\//.test(text)) pre.outerHTML = cmdHtml(text);
  });
  const links = [...app.querySelectorAll('.guide-toc a')];
  links.forEach(a => a.addEventListener('click', e => {
    e.preventDefault();
    const target = document.getElementById(a.dataset.to);
    if (target) target.scrollIntoView({behavior: reduceMotion() ? 'auto' : 'smooth'});
  }));
  /* Mark the section being read in the list on the left. */
  const sections = [...app.querySelectorAll('.guide-main .md h2')];
  const onScroll = () => {
    if (!document.body.contains(app.querySelector('.guide'))) { window.removeEventListener('scroll', onScroll); return; }
    let cur = sections[0];
    sections.forEach(h => { if (h.getBoundingClientRect().top < 120) cur = h; });
    links.forEach(a => a.classList.toggle('on', cur && a.dataset.to === cur.id));
  };
  window.addEventListener('scroll', onScroll, {passive: true});
  onScroll();
}

/* ---------- course page ---------- */

function codeHtml(c) {
  if (STATIC) return '';
  if (!c.solution_dir) {
    return '<section class="panel"><h2>Start</h2><p>One click makes your code folder with the starter files, in <code>solutions/' + esc(c.slug) + '</code>.</p>' +
      '<button type="button" class="btn block" data-start="' + esc(c.slug) + '">Start this course</button><div class="starterr" role="alert"></div></section>';
  }
  return '<section class="panel">' + pathHtml(c.solution_dir, 36) + openButtons(c) +
    '<p class="dim small">Run tests on each stage page, or from a terminal in the crux folder with <code>python cli/crux.py test --course ' + esc(c.slug) + '</code>.</p></section>';
}

const openButtons = c => '<div class="actions">' +
  (c.editor ? '<button type="button" class="btn s ghost" data-open="code" data-slug="' + esc(c.slug) + '">' + I.code + 'Open in VS Code</button>' : '') +
  '<button type="button" class="btn s ghost" data-open="folder" data-slug="' + esc(c.slug) + '">' + I.folder + 'Open folder</button></div><div class="openerr" role="alert"></div>';

function stageRow(slug, s) {
  const state = s.status === 'passed' ? '<span class="state ok">Passed</span>'
    : s.status === 'current' ? '<span class="state warn">Up next' + (s.attempts ? ' · ' + plural(s.attempts, 'try', 'tries') : '') + '</span>'
    : s.status === 'locked' ? '<span class="vh">Locked</span>' : '';
  const body = mark(s.status) + '<span class="n">' + s.n + '</span><span class="what"><b>' + esc(s.title) + '</b>' +
    '<span class="meta">' + esc(s.summary) + '</span></span>' + state;
  return '<li data-i="' + s.n + '">' + (s.status === 'locked'
    ? '<div class="stage locked">' + body + '</div>'
    : '<a class="stage ' + esc(s.status) + '" href="#/c/' + enc(slug) + '/s/' + enc(s.id) + '">' + body + '</a>') + '</li>';
}

async function coursePage(slug) {
  const my = navId;
  setNav('courses');
  let c;
  try { c = await api('/courses/' + enc(slug)); } catch (e) {
    if (my === navId) handleError(e, {href: '#/', text: 'Back to courses'});
    return;
  }
  if (my !== navId) return;
  setTitle(c.title);
  const stages = c.stages || [];
  const passed = stages.filter(s => s.status === 'passed').length;
  const total = stages.length;
  const cur = stages.find(s => s.status === 'current');
  const pct = total ? Math.round(passed * 100 / total) : 0;

  const chips = (c.language ? '<span class="chip">' + esc(c.language) + '</span>' : '') +
    '<span class="chip">' + plural(total, 'stage', 'stages') + '</span>' +
    ((c.checked_against || []).length ? '<span class="chip">Checked against ' + esc(c.checked_against.join(', ')) + '</span>' : '');

  const list = groups(c).map(g =>
    (g.title ? '<div class="part-head"><span>' + esc(g.title) + '</span></div>' : '') +
    '<ol class="stages">' + g.stages.map(s => stageRow(slug, s)).join('') + '</ol>').join('');

  let side;
  if (STATIC) {
    side = '<section class="panel"><h2>' + plural(total, 'stage', 'stages') + '</h2>' +
      (stages.length ? '<a class="btn block" href="#/c/' + enc(slug) + '/s/' + enc(stages[0].id) + '">Read stage 1</a>' : '') + '</section>' +
      '<section class="panel"><h2>Already set up?</h2><p>From the crux folder:</p>' + cmdHtml('python cli/crux.py start ' + slug) +
      '<p class="dim small">New here? Read the <a href="#/guide">guide</a>.</p></section>';
  } else {
    const go = cur
      ? '<a class="btn block" href="#/c/' + enc(slug) + '/s/' + enc(cur.id) + '">' + (passed ? 'Continue with stage ' : 'Start with stage ') + cur.n + '</a>'
      : total && passed === total ? '<p class="ok"><b>All stages passed.</b></p>' +
        (c.future ? '<a class="btn block" href="' + futureHref(slug) + '">' + I.future + 'Read the future scope</a>' : '') : '';
    side = '<section class="panel"><div class="row"><h2>Progress</h2><span class="dim">' + passed + ' of ' + total + '</span></div>' +
      '<div class="bar" role="progressbar" aria-label="Stages passed" aria-valuemin="0" aria-valuemax="' + total +
      '" aria-valuenow="' + passed + '"><i data-w="' + pct + '"></i></div>' + go + '</section>' + codeHtml(c);
  }

  show('<div class="wrap">' +
    '<a class="crumb" href="#/">' + I.back + 'All courses</a>' +
    '<div class="hero">' + tile(slug, 'lg') + '<div><h1 class="page-title">' + esc(c.title) + '</h1><p class="lead">' + esc(c.summary) + '</p>' +
    '<div class="chips">' + chips + '</div></div></div>' +
    '<div class="course-page"><div class="course-main">' +
    (STATIC ? '<section class="panel setup"><h2>Start this course</h2>' + installHtml(slug) + '</section>' : '') +
    '<section class="panel stage-list"><div class="row"><h2>Stages</h2><span class="dim small">Each stage opens when you pass the one before it</span></div>' + list + '</section>' +
    futurePanel(c) +
    '</div><aside class="course-side" aria-label="Progress and setup">' + side + '</aside></div></div>');
}

function futurePanel(c) {
  const ideas = futureIdeas(c.future);
  if (!ideas.length) return '';
  return '<section class="panel future-panel"><div class="row"><h2>Future scope</h2>' +
    '<span class="dim small">Untested ideas for after the last stage</span></div>' +
    '<ul class="ideas">' + ideas.map(t => '<li>' + I.future + '<span>' + esc(t) + '</span></li>').join('') + '</ul>' +
    '<a class="more" href="' + futureHref(c.slug) + '">Read the future scope' + I.arrow + '</a></section>';
}

/* ---------- stage page ---------- */

function railHtml(course, id) {
  const slug = course.slug;
  const items = groups(course).map(g =>
    (g.title ? '<p class="rail-part">' + esc(g.title) + '</p>' : '') + g.stages.map(s => {
      const inner = mark(s.status) + '<span class="rn">' + s.n + '</span><span class="rt">' + esc(s.title) + '</span>';
      return s.status === 'locked'
        ? '<span class="item locked">' + inner + '<span class="vh">Locked</span></span>'
        : '<a href="#/c/' + enc(slug) + '/s/' + enc(s.id) + '" class="item' + (s.id === id ? ' on' : '') + '"' +
          (s.id === id ? ' aria-current="page"' : '') + '>' + inner + '</a>';
    }).join('')).join('');
  const here = id === 'future';
  const future = course.future
    ? '<p class="rail-part">Beyond the tests</p><a href="' + futureHref(slug) + '" class="item future' + (here ? ' on' : '') + '"' +
      (here ? ' aria-current="page"' : '') + '><span class="mark idea" aria-hidden="true">' + I.future + '</span>' +
      '<span class="rn"></span><span class="rt">Future scope</span></a>'
    : '';
  const open = window.matchMedia('(max-width:760px)').matches ? '' : ' open';
  return '<details class="rail"' + open + '><summary>All stages</summary><nav aria-label="Stages">' +
    '<a class="back" href="#/c/' + enc(slug) + '">' + I.back + '<span>' + esc(course.title) + '</span></a>' + items + future + '</nav></details>';
}

function lockedView(course, id) {
  const stages = course.stages || [];
  const s = stages.find(st => st.id === id);
  const cur = stages.find(st => st.status === 'current');
  setTitle('Locked stage');
  show('<div class="work"><div id="railbox">' + railHtml(course, id) + '</div><div class="doc"><div class="doc-head">' +
    '<p class="eyebrow">' + (s ? 'Stage ' + s.n + ' of ' + stages.length : 'Stage') + '</p><h1>' + (s ? esc(s.title) : 'Stage locked') + '</h1></div>' +
    '<div class="notice"><h2>This stage is locked</h2><p>It opens when the stage before it passes.</p>' +
    (cur ? '<p><a class="btn s" href="#/c/' + enc(course.slug) + '/s/' + enc(cur.id) + '">Go to stage ' + cur.n + ': ' + esc(cur.title) + '</a></p>' : '') +
    '</div></div></div>');
}

function readingHtml(list, slug, id) {
  if (!list || !list.length) return '<p class="dim">There is nothing to read first for this stage.</p>';
  return list.map((r, i) => {
    const key = 'read:' + slug + ':' + id + ':' + i;
    const ok = /^https?:\/\//i.test(r.url || '');
    return '<label class="read"><input type="checkbox" data-key="' + esc(key) + '"' + (store.get(key) ? ' checked' : '') + '>' +
      '<span>' + (ok ? '<a href="' + esc(r.url) + '" target="_blank" rel="noopener noreferrer">' + esc(r.title) + '</a>' : esc(r.title)) +
      (r.where ? '<span class="where">' + esc(r.where) + '</span>' : '') + '</span></label>';
  }).join('');
}

function resultBlock(r, extra) {
  const parts = [];
  if (r.message) parts.push('<p class="msg">' + esc(r.message) + '</p>');
  if (r.expected != null) parts.push('<p class="label">Expected</p><pre><code>' + esc(r.expected) + '</code></pre>');
  if (r.actual != null) parts.push('<p class="label">What your program gave</p><pre><code>' + esc(r.actual) + '</code></pre>');
  return parts.join('') + (extra || '');
}

function pagerHtml(course, id) {
  const stages = course.stages || [];
  const i = stages.findIndex(s => s.id === id);
  const prev = stages[i - 1], next = stages[i + 1];
  const link = (s, dir) => '<a class="pg ' + dir + '" href="#/c/' + enc(course.slug) + '/s/' + enc(s.id) + '"><span class="dim small">' +
    (dir === 'prev' ? 'Previous' : 'Next') + '</span><b>' + s.n + '. ' + esc(s.title) + '</b></a>';
  const nextHtml = !next
    ? (course.future ? '<a class="pg next" href="' + futureHref(course.slug) + '"><span class="dim small">After the last stage</span><b>Future scope</b></a>' : '<span></span>')
    : next.status === 'locked' ? '<span class="pg next locked"><span class="dim small">Next</span><b>' + next.n + '. ' + esc(next.title) + '</b><span class="dim small">Opens when this stage passes</span></span>'
    : link(next, 'next');
  return '<nav class="pager" aria-label="Stages">' + (prev ? link(prev, 'prev') : '<span></span>') + nextHtml + '</nav>';
}

async function stagePage(slug, id) {
  const my = navId;
  const stale = () => my !== navId;
  setNav('courses');
  const [cr, sr] = await Promise.allSettled([api('/courses/' + enc(slug)), api('/courses/' + enc(slug) + '/stages/' + enc(id))]);
  if (stale()) return;
  if (cr.status === 'rejected') return handleError(cr.reason, {href: '#/', text: 'Back to courses'});
  let course = cr.value;
  if (sr.status === 'rejected') {
    const e = sr.reason;
    if (e.status === 403) return lockedView(course, id);
    return handleError(e, {href: '#/c/' + enc(slug), text: 'Back to the course'});
  }
  let st = sr.value;
  setTitle('Stage ' + st.n + ': ' + st.title);

  const readingCard = '<section class="part reading"><h2>Read first</h2>' + readingHtml(st.reading, slug, id) + '</section>';
  let lessonTop = '', lessonBottom = '', explainPrompt = '';
  if (st.lesson) {
    const parts = splitLesson(st.lesson);
    const card = t => t ? '<section class="part md">' + markdown(t) + '</section>' : '';
    lessonTop = card(parts.before);
    lessonBottom = card(parts.after);
    explainPrompt = parts.explain ? '<div class="md">' + markdown(parts.explain) + '</div>' : '';
  } else {
    lessonTop = '<section class="part"><h2>Lesson</h2><p class="dim">The lesson for this stage is not written yet. The reading and the tests still work.</p></section>';
    lessonBottom = '<section class="part"><h2>The command</h2><p>Your program must accept this command. <code>IN</code> and <code>OUT</code> stand for file paths that the tester gives your program.</p>' +
      '<pre><code>' + esc(st.command) + '</code></pre></section>';
  }
  const total = (course.stages || []).length;
  const part = partOf(course, st.n);

  const testsSection = STATIC
    ? '<section><h2>Tests</h2>' + againHtml(slug) + '</section>'
    : '<section><h2>Tests</h2><div id="codebox"></div>' +
      '<button type="button" class="btn block" id="run">' + I.play + 'Run tests</button>' +
      '<p class="dim small kbd-hint">or press <kbd>Ctrl</kbd> + <kbd>Enter</kbd></p>' +
      '<div class="running" id="running" role="status"><span class="dot" aria-hidden="true"></span><span>Running. This can take a few seconds.</span></div>' +
      '<div id="result" aria-live="polite"></div><div id="nextbox"></div></section><section id="help"></section>';

  show('<div class="work"><div id="railbox"></div><div class="doc">' +
    '<div class="doc-head"><p class="eyebrow">Stage ' + st.n + ' of ' + total + (part ? ' · ' + esc(part) : '') + '</p>' +
    '<h1>' + esc(st.title) + '</h1><p class="lead">' + esc(st.summary) + ' <span class="pill" id="statuspill"></span></p></div>' +
    lessonTop + readingCard + lessonBottom +
    '<section class="part" id="solbox" hidden></section><div id="pagerbox"></div></div>' +
    '<aside class="side" aria-label="Your work">' + testsSection +
    '<section><h2><label for="explain">Explain it back</label></h2>' +
    (explainPrompt || '<p>Write in your own words what this stage does and why it works.</p>') +
    '<textarea id="explain" placeholder="Your answer"></textarea></section>' +
    '<section><h2><label for="notes">Notes</label></h2><textarea id="notes" placeholder="Anything to remember"></textarea>' +
    '<p class="dim small">Notes and answers are saved in this browser only.</p></section>' +
    '</aside></div>');

  const $ = sel => app.querySelector(sel);
  let hintHtml = null;
  let solHtml = null;

  [['notes', 'notes:'], ['explain', 'explain:']].forEach(([elId, prefix]) => {
    const el = $('#' + elId);
    const key = prefix + slug + ':' + id;
    el.value = store.get(key);
    el.addEventListener('input', () => store.set(key, el.value));
  });
  app.querySelectorAll('input[type=checkbox][data-key]').forEach(cb =>
    cb.addEventListener('change', () => store.set(cb.dataset.key, cb.checked ? '1' : '')));

  function nextStageOf() {
    const stages = course.stages || [];
    const i = stages.findIndex(s => s.id === id);
    return i >= 0 ? stages[i + 1] : null;
  }

  function drawStatic() {
    $('#railbox').innerHTML = railHtml(course, id);
    const here = $('#railbox .item.on');
    if (here) here.scrollIntoView({block: 'nearest'});
    $('#pagerbox').innerHTML = pagerHtml(course, id);
    const pill = $('#statuspill');
    if (STATIC) { if (pill) pill.remove(); return; }
    pill.textContent = statusOf(st.status);
    pill.className = 'pill ' + (st.status === 'passed' ? 'ok' : st.status === 'current' ? 'warn' : '');
    $('#codebox').innerHTML = course.solution_dir
      ? pathHtml(course.solution_dir, 40) + openButtons(course)
      : '<div class="notice"><p><strong>No code folder yet.</strong> Start the course first.</p>' +
        '<button type="button" class="btn s" data-start="' + esc(slug) + '">Start this course</button><div class="starterr" role="alert"></div></div>';
    if (st.status === 'passed' && !$('#nextbox').innerHTML) drawNext(null);
  }

  function drawNext(unlockedId) {
    const stages = course.stages || [];
    const nxt = unlockedId ? stages.find(s => s.id === unlockedId) : nextStageOf();
    const box = $('#nextbox');
    if (!nxt || nxt.status === 'locked') { box.innerHTML = ''; return; }
    box.innerHTML = '<a class="btn block next" href="#/c/' + enc(slug) + '/s/' + enc(nxt.id) + '">' +
      (unlockedId ? 'Unlocked: ' : 'Next: ') + 'stage ' + nxt.n + I.arrow + '</a>';
  }

  if (STATIC) { drawStatic(); return; }

  async function openHelp(btn, what, use) {
    btn.disabled = true;
    try {
      const data = await api('/courses/' + enc(slug) + '/stages/' + enc(id) + '/' + what);
      if (stale()) return;
      use(data);
      drawSide();
    } catch (e) {
      if (stale()) return;
      btn.disabled = false;
      $('#helperr').innerHTML = '<p class="bad">' + esc(e.status === 0 ? 'The Crux server cannot be reached.' : e.message) + '</p>';
    }
  }

  /* Tries, hint and solution. The solution itself opens in the wide middle column. */
  function drawSide() {
    const used = st.attempts || 0;
    const line = (name, available, after, btnId, shown) => '<div class="helprow"><span>' + name + '</span>' +
      (shown ? '<span class="dim">' + shown + '</span>'
        : available ? '<button type="button" class="btn s ghost" id="' + btnId + '">Show ' + name.toLowerCase() + '</button>'
        : '<span class="dim">after ' + plural(Math.max(0, after - used), 'more try', 'more tries') + '</span>') + '</div>';
    $('#help').innerHTML = '<h2>Help</h2>' +
      '<div class="helprow" title="A try is a failed run after you changed your code. Running the same code again does not count."><span>Failed tries</span><span class="dim">' + used + '</span></div>' +
      line('Hint', st.hint_available, st.hint_after || 7, 'showhint', hintHtml && 'open') +
      (hintHtml ? '<div class="md hint">' + hintHtml + '</div>' : '') +
      line('Solution', st.solution_available, st.solution_after || 10, 'showsol', solHtml && 'below the lesson') +
      '<div id="helperr" role="alert"></div>';
    const hb = $('#showhint');
    if (hb) hb.addEventListener('click', () => openHelp(hb, 'hint', h => {
      hintHtml = h.hint && h.hint.trim() ? markdown(h.hint) : '<p class="dim">There is no hint written for this stage yet.</p>';
    }));
    const sb = $('#showsol');
    if (sb) sb.addEventListener('click', () => openHelp(sb, 'solution', data => {
      const files = data.files || [];
      solHtml = files.length
        ? files.map(f => '<div class="file"><div class="name">' + esc(f.name) + '</div><pre><code>' + esc(f.content) + '</code></pre></div>').join('')
        : '<p class="dim">There are no solution files for this stage yet.</p>';
      const box = $('#solbox');
      box.innerHTML = '<h2 tabindex="-1">Solution</h2>' + solHtml;
      box.hidden = false;
      box.scrollIntoView({behavior: reduceMotion() ? 'auto' : 'smooth'});
      box.querySelector('h2').focus({preventScroll: true});
    }));
  }

  function drawResult(resp) {
    const results = resp.results || [];
    const last = results[results.length - 1];
    const box = $('#result');
    if (!last) { box.innerHTML = '<div class="result fault"><h3>No result</h3><p>The server returned no test results.</p></div>'; return; }
    const earlier = results.slice(0, -1);
    const earlierHtml = earlier.length
      ? '<ul class="earlier">' + earlier.map(r => '<li class="' + (r.passed ? 'ok' : 'bad') + '">' + (r.passed ? 'Passed' : 'Failed') + ': stage ' + esc(r.stage) + '</li>').join('') + '</ul>' : '';
    const dur = last.duration_ms != null ? '<p class="dim small">Took ' + (last.duration_ms / 1000).toFixed(1) + ' seconds.</p>' : '';
    if (resp.regression) {
      const bad = results.find(r => !r.passed) || last;
      const stg = (course.stages || []).find(s => s.id === bad.stage);
      box.innerHTML = '<div class="result fail"><h3>An earlier stage no longer passes</h3>' +
        '<p>Stage ' + (stg ? stg.n + ': ' + esc(stg.title) : esc(bad.stage)) + ' passed before, but it fails now. Fix it first. This stage was not run, and this run did not use a try.</p>' +
        resultBlock(bad) + earlierHtml + '</div>';
    } else if (last.error) {
      box.innerHTML = '<div class="result fault"><h3>The tester has a fault</h3>' +
        '<p>This is a problem in the test, not in your code. It did not use a try. Run the tests again. If it keeps happening, the test needs fixing.</p>' +
        resultBlock(last) + earlierHtml + '</div>';
    } else if (last.passed) {
      box.innerHTML = '<div class="result pass"><h3>Passed</h3><p>Your program gave the right answers.</p>' + dur + earlierHtml + '</div>';
    } else {
      box.innerHTML = '<div class="result fail"><h3>Failed</h3>' + resultBlock(last, dur) + earlierHtml + '</div>';
    }
    // A Python error names the problem on its last line, so show the end of it.
    box.querySelectorAll('pre').forEach(p => { if (p.textContent.startsWith('Traceback')) p.scrollTop = p.scrollHeight; });
  }

  async function refreshCourse() {
    try { course = await api('/courses/' + enc(slug)); } catch (e) { /* keep old list */ }
  }

  const runBtn = $('#run');
  async function runTests() {
    if (runBtn.disabled) return;
    runBtn.disabled = true;
    runBtn.setAttribute('aria-busy', 'true');
    $('#running').classList.add('on');
    $('#result').innerHTML = '';
    try {
      const resp = await api('/courses/' + enc(slug) + '/test', {stage: id});
      if (stale()) return;
      if (resp.stage) st = Object.assign({}, st, resp.stage);
      await refreshCourse();
      if (stale()) return;
      drawResult(resp);
      drawSide();
      drawStatic();
      if (resp.unlocked) drawNext(resp.unlocked);
    } catch (e) {
      if (stale()) return;
      const msg = e.status === 0
        ? '<h3>Cannot reach the Crux server</h3><p>The tests did not run. Check that Crux is still running in its terminal, then try again.</p>'
        : '<h3>The tests did not run</h3><p>' + esc(e.message) + '</p>' +
          (!course.solution_dir ? '<p>Start the course first with the Start this course button.</p>' : '');
      $('#result').innerHTML = '<div class="result fault" role="alert">' + msg + '</div>';
    } finally {
      if (!stale()) {
        runBtn.disabled = false;
        runBtn.removeAttribute('aria-busy');
        $('#running').classList.remove('on');
      }
    }
  }
  runBtn.addEventListener('click', runTests);
  runShortcut = runTests;

  drawStatic();
  drawSide();
  if (st.last_result) {
    const lr = st.last_result;
    if (lr && typeof lr === 'object' && lr.stage) {
      drawResult({results: [lr], regression: false});
      $('#result').insertAdjacentHTML('afterbegin', '<p class="label">Last run</p>');
    }
  }
}

/* Ctrl+Enter (Cmd+Enter on a Mac) runs the tests of the stage on screen. */
let runShortcut = null;
document.addEventListener('keydown', e => {
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && runShortcut && app.querySelector('#run')) {
    e.preventDefault();
    runShortcut();
  }
});

window.matchMedia('(max-width:760px)').addEventListener('change', e => {
  const r = app.querySelector('details.rail');
  if (r) r.open = !e.matches;
});

/* Copy, Start and Open buttons, for every page. */
app.addEventListener('click', async e => {
  const copy = e.target.closest('[data-copy]');
  if (copy) {
    const label = copy.getAttribute('aria-label');
    try {
      await navigator.clipboard.writeText(copy.dataset.copy);
      copy.innerHTML = I.copied;
      copy.classList.add('done');
      copy.setAttribute('aria-label', 'Copied');
      copy.title = 'Copied';
    } catch (err) {
      copy.title = 'Could not copy. Select the text and copy it yourself.';
    }
    setTimeout(() => { copy.innerHTML = I.copy; copy.classList.remove('done'); copy.setAttribute('aria-label', label); copy.title = label; }, 1500);
    return;
  }
  const start = e.target.closest('[data-start]');
  if (start) {
    start.disabled = true;
    try {
      await api('/courses/' + enc(start.dataset.start) + '/start', {});
      route();
    } catch (err) {
      start.disabled = false;
      const box = start.parentElement.querySelector('.starterr');
      if (box) box.innerHTML = '<p class="bad small">' + esc(err.status === 0 ? 'The Crux server cannot be reached.' : err.message) + '</p>';
    }
    return;
  }
  const open = e.target.closest('[data-open]');
  if (open) {
    open.disabled = true;
    const box = open.closest('.actions').nextElementSibling;
    try {
      await api('/courses/' + enc(open.dataset.slug) + '/open', {with: open.dataset.open});
      if (box) box.innerHTML = '';
    } catch (err) {
      if (box) box.innerHTML = '<p class="bad small">' + esc(err.status === 0 ? 'The Crux server cannot be reached.' : err.message) + '</p>';
    }
    setTimeout(() => { open.disabled = false; }, 800);
  }
});

/* ---------- router ---------- */

let navId = 0;
/* ---------- future scope page ---------- */

async function futurePage(slug) {
  const my = navId;
  setNav('courses');
  let course;
  try { course = await api('/courses/' + enc(slug)); } catch (e) {
    if (my === navId) handleError(e, {href: '#/', text: 'Back to courses'});
    return;
  }
  if (my !== navId) return;
  setTitle('Future scope · ' + course.title);
  const stages = course.stages || [];
  const last = stages[stages.length - 1];
  const body = course.future
    ? '<div class="md">' + markdown(course.future) + '</div>'
    : '<p class="dim">This course has no future scope written yet.</p>';
  show('<div class="work no-side"><div id="railbox">' + railHtml(course, 'future') + '</div><div class="doc">' +
    '<div class="doc-head"><p class="eyebrow">Beyond the tests</p><h1>Future scope</h1>' +
    '<p class="lead">Where to take the project after the last stage. None of this is tested: measure it and write down what you find.</p></div>' +
    '<section class="part">' + body + '</section>' +
    (last ? '<nav class="pager" aria-label="Stages"><a class="pg prev" href="#/c/' + enc(slug) + '/s/' + enc(last.id) + '"><span class="dim small">Previous</span><b>' +
      last.n + '. ' + esc(last.title) + '</b></a><a class="pg next" href="#/c/' + enc(slug) + '"><span class="dim small">Back to</span><b>The course page</b></a></nav>' : '') +
    '</div></div>');
}

function route() {
  const my = ++navId;
  runShortcut = null;
  const parts = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent);
  let p;
  if (parts[0] === 'guide') p = guidePage();
  else if (parts[0] === 'c' && parts[1] && parts[2] === 's' && parts[3]) p = stagePage(parts[1], parts[3]);
  else if (parts[0] === 'c' && parts[1] && parts[2] === 'future') p = futurePage(parts[1]);
  else if (parts[0] === 'c' && parts[1]) p = coursePage(parts[1]);
  else p = catalogue();
  return p.catch(e => { if (my === navId) handleError(e); });
}
window.addEventListener('hashchange', route);
route();
