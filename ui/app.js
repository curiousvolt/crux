'use strict';
/* Crux UI. Plain JavaScript. Talks to the local API in CONTRACT.md section 8. */

const app = document.getElementById('app');
/* On the public website (built by site/build.py) there is no local server: lessons come from static JSON
   files, and running tests, hints and solutions need Crux installed on the learner's own computer. */
const STATIC = document.documentElement.dataset.mode === 'static';
const REPO = 'https://github.com/curiousvolt/crux';
/* A command with a Copy button. The click is handled once, for the whole page, further down. */
const cmdHtml = text =>
  '<div class="cmd"><pre><code>' + esc(text) + '</code></pre>' +
  '<button type="button" class="copy" data-copy="' + esc(text) + '">Copy</button></div>';
const installHtml = slug =>
  '<p>Paste this into a terminal. It downloads only this course, sets up your code folder and opens the course in your browser:</p>' +
  cmdHtml('git clone --filter=blob:none --sparse ' + REPO + '\ncd crux\ngit sparse-checkout set cli ui courses/' + slug +
    '\npython cli/crux.py start ' + slug) +
  '<p class="dim">Needs Python 3.14 and Git' + (slug === 'msg-bus' ? ', and g++ (on Windows, from MSYS2)' : '') +
  '. Next time, from the crux folder, only the last line. New here? Read the <a href="#/guide">guide</a>.</p>';

/* ---------- small helpers ---------- */

const ESC = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ESC[c]);
const enc = encodeURIComponent;
const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many);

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

/* ---------- shared view pieces ---------- */

const ICON_PATHS = {
  compression: '<path d="M5 5h22M8 11h16M12 16h8M8 21h16M5 27h22"/>',
  'agent-energy': '<path d="M5 27h22M8 27v-7M13.3 27v-12M18.7 27v-9M24 27V5"/>',
  'msg-bus': '<circle cx="6" cy="16" r="3"/><circle cx="26" cy="7" r="3"/><circle cx="26" cy="16" r="3"/><circle cx="26" cy="25" r="3"/><path d="M9 16h14M9 15l14-7M9 17l14 7"/>',
  'crash-db': '<ellipse cx="16" cy="8" rx="9" ry="3.5"/><path d="M7 8v8c0 1.9 4 3.5 9 3.5s9-1.6 9-3.5V8M7 16v8c0 1.9 4 3.5 9 3.5s9-1.6 9-3.5v-8"/>'
};
const ICON_DEFAULT = '<path d="M4 10l12-6 12 6-12 6zM4 16l12 6 12-6M4 22l12 6 12-6"/>';
const icon = (slug, size) =>
  '<svg width="' + size + '" height="' + size + '" viewBox="0 0 32 32" aria-hidden="true" focusable="false" fill="none" stroke="#f2a541" stroke-width="2.2">' +
  (ICON_PATHS[slug] || ICON_DEFAULT) + '</svg>';

const STATUS_TEXT = {passed: 'Passed', current: 'Up next', locked: 'Locked', open: 'Open to read'};

const statusOf = s => STATUS_TEXT[s] || s;

function setBars(root) {
  root.querySelectorAll('[data-w]').forEach(el => { el.style.width = el.dataset.w + '%'; });
  root.querySelectorAll('[data-i]').forEach(el => { el.style.setProperty('--i', el.dataset.i); });
}

function setTitle(text) { document.title = text ? text + ' - Crux' : 'Crux'; }

function setNav(on) {
  document.getElementById('nav-courses').classList.toggle('on', on);
  document.getElementById('nav-guide').classList.toggle('on', !on);
}

function show(html, focus) {
  app.innerHTML = html;
  setBars(app);
  const h = app.querySelector('h1');
  if (h) { h.tabIndex = -1; if (focus !== false) h.focus({preventScroll: true}); }
  window.scrollTo(0, 0);
}

function offlineView() {
  show('<div class="wrap"><h1>Cannot reach the Crux server</h1>' +
    '<div class="notice err"><p>This page needs the Crux server, and it is not answering.</p>' +
    '<p>Start it in a terminal, from the Crux folder:</p><pre><code>python cli/crux.py serve</code></pre>' +
    '<p>Then open <code>http://127.0.0.1:8787</code> and press the button below.</p>' +
    '<p><button type="button" class="btn s" id="retry">Try again</button></p></div></div>');
  document.getElementById('retry').addEventListener('click', route);
}

function errorView(err, back) {
  show('<div class="wrap"><h1>Something went wrong</h1><div class="notice err"><p>' + esc(err.message) + '</p>' +
    (back ? '<p><a href="' + back.href + '">' + esc(back.text) + '</a></p>' : '') + '</div></div>');
}

function handleError(err, back) {
  if (err.status === 0) offlineView(); else errorView(err, back);
}

/* ---------- catalogue ---------- */

async function catalogue() {
  const my = navId;
  setTitle('Courses');
  setNav(true);
  let data;
  try { data = await api('/courses'); } catch (e) { if (my === navId) handleError(e); return; }
  if (my !== navId) return;
  const list = data.courses || [];
  const cards = list.map(c =>
    '<a class="card course" href="#/c/' + enc(c.slug) + '">' + icon(c.slug, 32) +
    '<h2>' + esc(c.title) + '</h2><p>' + esc(c.summary) + '</p>' +
    '<footer><span>' + plural(c.stages_total, 'stage', 'stages') + '</span>' +
    (STATIC ? '' : '<span>' + c.stages_passed + ' of ' + c.stages_total + ' passed</span>') + '</footer></a>').join('');
  show('<div class="wrap"><h1>Courses</h1>' +
    (STATIC
      ? '<p class="intro">Each course is one real project that you build yourself, stage by stage. The tests run on your own computer and check your work against real tools such as zlib, SQLite and nats-server. You can read every lesson here.</p>'
      : '<p class="intro">Each course is one project that you build stage by stage. A stage opens when the test for the stage before it passes.</p>') +
    (list.length ? '<div class="grid">' + cards + '</div>' : '<p class="dim">The server has no courses.</p>') +
    (STATIC ? '<section class="card how"><h2>How it works</h2><ol>' +
      '<li><b>Pick a course</b><span>Read any lesson here first. Nothing to install to look around.</span></li>' +
      '<li><b>Paste four lines</b><span>Each course page has them. They download that course only and open it.</span></li>' +
      '<li><b>Build and test</b><span>Write the code in your own editor. The tests run on your computer.</span></li>' +
      '</ol><p class="dim how-more">Everything else, from what to install to what to do when you finish: <a href="#/guide">read the guide</a>.</p></section>' : '') + '</div>');
}

/* ---------- guide ---------- */

/* GUIDE.md, with a list of its sections that stays beside it on wide screens. */
async function guidePage() {
  const my = navId;
  setTitle('Guide');
  setNav(false);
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
    '<div class="guide-main"><h1>How Crux works</h1><p class="lead">Everything from what to install to what to do when you finish a course.</p>' +
    '<div class="md">' + (md ? markdown(md) : '<p class="dim">The guide is not written yet.</p>') + '</div></div></div>');
  app.querySelectorAll('.guide-main .md h2').forEach(h => { h.id = slugOf(h.textContent); });
  app.querySelectorAll('.guide-main .md pre').forEach(pre => {
    const text = pre.textContent;
    if (/^(git|python|cd) /m.test(text) && !/^crux\//.test(text)) pre.outerHTML = cmdHtml(text);
  });
  app.querySelectorAll('.guide-toc a').forEach(a => a.addEventListener('click', e => {
    e.preventDefault();
    const target = document.getElementById(a.dataset.to);
    if (target) target.scrollIntoView({behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
  }));
}

/* ---------- course page ---------- */

/* Before setup: how to create the solution folder. After: where it is. */
/* On the website: the short reminder for the side panels. The full set-up sits on the course page. */
const againHtml = slug =>
  '<p>Tests run on your own computer. Set up once with the four lines on the <a href="#/c/' + enc(slug) + '">course page</a>. After that, from the crux folder:</p>' +
  cmdHtml('python cli/crux.py start ' + slug) + '<p class="dim">New here? Read the <a href="#/guide">guide</a>.</p>';

function setupHtml(c) {
  if (STATIC) return '<h2>Already set up?</h2><p>From the crux folder:</p>' + cmdHtml('python cli/crux.py start ' + c.slug) +
    '<p class="dim">New here? Read the <a href="#/guide">guide</a>.</p>';
  if (c.solution_dir) {
    return '<h2>Your code</h2><p class="dim">The tests run the program in this folder.</p>' +
      cmdHtml(c.solution_dir) +
      '<p class="dim">You can also test from a terminal in the Crux folder:</p>' +
      cmdHtml('python cli/crux.py test --course ' + c.slug);
  }
  return '<h2>Start</h2><p>One click makes your code folder with the starter files.</p>' +
    '<button type="button" class="btn s" data-start="' + esc(c.slug) + '">Start this course</button>' +
    '<p class="dim">The folder is <code>solutions/' + esc(c.slug) + '</code> inside the Crux folder.</p><div class="starterr" role="alert"></div>';
}

async function coursePage(slug) {
  const my = navId;
  setNav(true);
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
  let go = '';
  if (STATIC && stages.length) {
    go = '<a class="btn" href="#/c/' + enc(slug) + '/s/' + enc(stages[0].id) + '">Read stage 1</a>';
  } else if (cur) {
    go = '<a class="btn" href="#/c/' + enc(slug) + '/s/' + enc(cur.id) + '">' +
      (passed ? 'Continue with stage ' : 'Start with stage ') + cur.n + '</a>';
  } else if (total && passed === total) {
    go = '<span class="pill ok">All stages passed</span>';
  }
  const stageHtml = stages.map(s => {
    const state = s.status === 'passed'
      ? '<small class="ok"><span aria-hidden="true">&#10003;</span><span class="vh">Passed</span></small>'
      : s.status === 'locked' ? '<small class="vh">Locked</small>'
      : s.status === 'open' ? ''
      : '<small class="pill warn">' + statusOf(s.status) + (s.attempts ? ', ' + plural(s.attempts, 'failed try', 'failed tries') : '') + '</small>';
    const body = '<span class="n">' + s.n + '</span><span class="what"><b>' + esc(s.title) + '</b><span class="meta">' +
      esc(s.summary) + '</span></span>' + state;
    return '<li data-i="' + s.n + '">' + (s.status === 'locked'
      ? '<div class="stage locked">' + body + '</div>'
      : '<a class="stage ' + esc(s.status) + '" href="#/c/' + enc(slug) + '/s/' + enc(s.id) + '">' + body + '</a>') + '</li>';
  }).join('');
  show('<div class="wrap course-page"><div class="course-main">' +
    '<a class="crumb" href="#/">&larr; All courses</a>' +
    '<h1>' + esc(c.title) + '</h1><p class="lead">' + esc(c.summary) + '</p>' +
    (STATIC ? '<section class="card setup"><h2>Start this course</h2>' + installHtml(c.slug) + '</section>' : '') +
    '<h2>Stages</h2><p class="dim">' + (STATIC ? 'On your own computer, each stage opens when you pass the one before it.' : 'Each stage opens when you pass the one before it.') + '</p>' +
    '<ol class="stages">' + stageHtml + '</ol></div>' +
    '<aside class="course-side" aria-label="Progress and setup"><section>' +
    (STATIC ? '<h2>' + plural(total, 'stage', 'stages') + '</h2>' :
    '<h2 class="row"><span>Progress</span><span class="dim">' + passed + ' of ' + total + '</span></h2>' +
    '<div class="bar" role="progressbar" aria-label="Stages passed" aria-valuemin="0" aria-valuemax="' + total +
    '" aria-valuenow="' + passed + '"><i data-w="' + pct + '"></i></div>') + go + '</section>' +
    '<section>' + setupHtml(c) + '</section></aside></div>');
}

/* ---------- stage page ---------- */

function railHtml(course, id) {
  const slug = course.slug;
  const items = (course.stages || []).map(s => {
    const tick = s.status === 'passed' ? '<span class="tick ok"><span aria-hidden="true">&#10003;</span><span class="vh">Passed</span></span>'
      : s.status === 'locked' ? '<span class="vh">Locked</span>' : '';
    const inner = '<span class="n">' + s.n + '</span><span>' + esc(s.title) + '</span>' + tick;
    return s.status === 'locked'
      ? '<span class="item locked">' + inner + '</span>'
      : '<a href="#/c/' + enc(slug) + '/s/' + enc(s.id) + '" class="' + (s.id === id ? 'on' : '') + '"' +
        (s.id === id ? ' aria-current="page"' : '') + '>' + inner + '</a>';
  }).join('');
  const open = window.matchMedia('(max-width:760px)').matches ? '' : ' open';
  return '<details class="rail"' + open + '><summary>All stages</summary><nav aria-label="Stages">' +
    '<a class="back" href="#/c/' + enc(slug) + '">&larr; Back to course</a>' + items + '</nav></details>';
}

function lockedView(course, id) {
  const stages = course.stages || [];
  const idx = stages.findIndex(s => s.id === id);
  const s = stages[idx];
  const cur = stages.find(st => st.status === 'current');
  setTitle('Locked stage');
  show('<div class="work"><div id="railbox">' + railHtml(course, id) + '</div><div class="doc"><h1>' +
    (s ? 'Stage ' + s.n + ': ' + esc(s.title) : 'Stage locked') + '</h1>' +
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

async function stagePage(slug, id) {
  const my = navId;
  const stale = () => my !== navId;
  setNav(true);
  const [cr, sr] = await Promise.allSettled([api('/courses/' + enc(slug)), api('/courses/' + enc(slug) + '/stages/' + enc(id))]);
  if (stale()) return;
  if (cr.status === 'rejected') return handleError(cr.reason, {href: '#/', text: 'Back to courses'});
  let course = cr.value;
  if (sr.status === 'rejected') {
    const e = sr.reason;
    if (stale()) return;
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

  show('<div class="work"><div id="railbox"></div><div class="doc">' +
    '<h1>Stage ' + st.n + ': ' + esc(st.title) + '</h1>' +
    '<p class="lead">' + esc(st.summary) + ' <span class="pill" id="statuspill"></span></p>' +
    lessonTop + readingCard + lessonBottom +
    '<section class="part" id="solbox" hidden></section></div>' +
    '<aside class="side" aria-label="Your work">' +
    (STATIC ? '<section><h2>Tests</h2>' + againHtml(slug) + '<div id="nextbox"></div></section>' :
    '<section><h2>Tests</h2><div id="nodir"></div>' +
    '<button type="button" class="btn" id="run">Run tests</button>' +
    '<div class="running" id="running" role="status"><span class="dot" aria-hidden="true"></span><span>Running. This can take a few seconds.</span></div>' +
    '<div id="result" aria-live="polite"></div><div id="nextbox"></div></section>' +
    '<section id="help"></section>') +
    '<section><h2><label for="notes">Notes</label></h2><textarea id="notes"></textarea></section>' +
    '<section><h2><label for="explain">Explain it back</label></h2>' +
    (explainPrompt || '<p>Write in your own words what this stage does and why it works.</p>') +
    '<textarea id="explain"></textarea><p class="dim small">Notes and answers are saved in this browser only.</p></section>' +
    '</aside></div>');

  const $ = sel => app.querySelector(sel);
  let hintHtml = null;
  let solHtml = null;

  /* notes and explain-it-back */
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
    $('#railbox').outerHTML = '<div id="railbox">' + railHtml(course, id) + '</div>';
    const pill = $('#statuspill');
    if (STATIC) { pill.remove(); drawNext(null); return; }
    pill.textContent = statusOf(st.status);
    pill.className = 'pill ' + (st.status === 'passed' ? 'ok' : st.status === 'current' ? 'warn' : '');
    $('#nodir').innerHTML = course.solution_dir ? '' :
      '<div class="notice"><p><strong>No code folder yet.</strong> Start the course first.</p>' +
      '<button type="button" class="btn s" data-start="' + esc(slug) + '">Start this course</button><div class="starterr" role="alert"></div></div>';
    if (st.status === 'passed' && !$('#nextbox').innerHTML) drawNext(null);
  }

  function drawNext(unlockedId) {
    const stages = course.stages || [];
    const nxt = unlockedId ? stages.find(s => s.id === unlockedId) : nextStageOf();
    const box = $('#nextbox');
    if (!nxt || nxt.status === 'locked') { box.innerHTML = ''; return; }
    box.innerHTML = '<p class="dim small">' + (unlockedId ? 'Unlocked: ' : 'Next: ') + esc(nxt.title) + '</p>' +
      '<a class="btn" href="#/c/' + enc(slug) + '/s/' + enc(nxt.id) + '">Go to stage ' + nxt.n + '</a>';
  }

  async function open(btn, what, use) {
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
        : available ? '<button type="button" class="btn s" id="' + btnId + '">Show ' + name.toLowerCase() + '</button>'
        : '<span class="dim">opens after ' + plural(Math.max(0, after - used), 'more failed try', 'more failed tries') + '</span>') + '</div>';
    $('#help').innerHTML = '<h2>Help</h2>' +
      '<div class="helprow" title="A try is a failed run after you changed your code. Running the same code again does not count."><span>Failed tries</span><span class="dim">' + used + '</span></div>' +
      line('Hint', st.hint_available, st.hint_after || 7, 'showhint', hintHtml && 'open') +
      (hintHtml ? '<div class="md hint">' + hintHtml + '</div>' : '') +
      line('Solution', st.solution_available, st.solution_after || 10, 'showsol', solHtml && 'below the lesson') +
      '<div id="helperr" role="alert"></div>';
    const hb = $('#showhint');
    if (hb) hb.addEventListener('click', () => open(hb, 'hint', h => {
      hintHtml = h.hint && h.hint.trim() ? markdown(h.hint) : '<p class="dim">There is no hint written for this stage yet.</p>';
    }));
    const sb = $('#showsol');
    if (sb) sb.addEventListener('click', () => open(sb, 'solution', data => {
      const files = data.files || [];
      solHtml = files.length
        ? files.map(f => '<div class="file"><div class="name">' + esc(f.name) + '</div><pre><code>' + esc(f.content) + '</code></pre></div>').join('')
        : '<p class="dim">There are no solution files for this stage yet.</p>';
      const box = $('#solbox');
      box.innerHTML = '<h2 tabindex="-1">Solution</h2>' + solHtml;
      box.hidden = false;
      box.scrollIntoView({behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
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
      ? '<ul class="earlier">' + earlier.map(r => '<li>' + (r.passed ? 'Passed' : 'Failed') + ': earlier stage ' + esc(r.stage) + '</li>').join('') + '</ul>' : '';
    const dur = last.duration_ms != null ? '<p class="dim">Took ' + (last.duration_ms / 1000).toFixed(1) + ' seconds.</p>' : '';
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
      box.innerHTML = '<div class="result pass"><h3>Passed</h3>' +
        '<p>Your program gave the right answers.</p>' + dur + earlierHtml + '</div>';
    } else {
      box.innerHTML = '<div class="result fail"><h3>Failed</h3>' + resultBlock(last, dur) + earlierHtml + '</div>';
    }
    // A Python error names the problem on its last line, so show the end of it.
    box.querySelectorAll('pre').forEach(p => { if (p.textContent.startsWith('Traceback')) p.scrollTop = p.scrollHeight; });
  }

  async function refreshCourse() {
    try { course = await api('/courses/' + enc(slug)); } catch (e) { /* keep old list */ }
  }

  if (STATIC) { drawStatic(); return; }
  const runBtn = $('#run');
  runBtn.addEventListener('click', async () => {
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
        ? '<h3>Cannot reach the Crux server</h3><p>The tests did not run. Check that <code>python cli/crux.py serve</code> is still running, then try again.</p>'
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
  });

  drawStatic();
  drawSide();
  if (st.last_result) {
    const lr = st.last_result;
    if (lr && typeof lr === 'object' && lr.stage) {
      drawResult({results: [lr], regression: false});
      $('#result').insertAdjacentHTML('afterbegin', '<p class="dim label">Last run</p>');
    }
  }
}

window.matchMedia('(max-width:760px)').addEventListener('change', e => {
  const r = app.querySelector('details.rail');
  if (r) r.open = !e.matches;
});

/* Copy buttons and Start buttons, for every page. */
app.addEventListener('click', async e => {
  const copy = e.target.closest('[data-copy]');
  if (copy) {
    try {
      await navigator.clipboard.writeText(copy.dataset.copy);
      copy.textContent = 'Copied';
    } catch (err) {
      copy.textContent = 'Select and copy';
    }
    setTimeout(() => { copy.textContent = 'Copy'; }, 1600);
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
      if (box) box.innerHTML = '<p class="bad">' + esc(err.status === 0 ? 'The Crux server cannot be reached.' : err.message) + '</p>';
    }
  }
});

/* ---------- router ---------- */

let navId = 0;
function route() {
  const my = ++navId;
  const parts = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent);
  let p;
  if (parts[0] === 'guide') p = guidePage();
  else if (parts[0] === 'c' && parts[1] && parts[2] === 's' && parts[3]) p = stagePage(parts[1], parts[3]);
  else if (parts[0] === 'c' && parts[1]) p = coursePage(parts[1]);
  else p = catalogue();
  return p.catch(e => { if (my === navId) handleError(e); });
}
window.addEventListener('hashchange', route);
route();
