// Chromium DevTools harness. Browser-side code returns counts only.
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const configurations = [[360, 1], [360, 2], [800, 1], [800, 2]];
const textOverflowCategories = ['math', 'code', 'table', 'heading', 'url', 'link',
  'caption', 'list_item', 'svg_text', 'ordinary_text'];
const height = 900;
const startupSetting = process.env.REFLOWBENCH_CHROME_STARTUP_SECONDS ?? '45';
const startupSeconds = Number(startupSetting);
if (/[^0-9]/.test(startupSetting) || startupSeconds < 1 || startupSeconds > 300) {
  throw new Error('REFLOWBENCH_CHROME_STARTUP_SECONDS must be a whole decimal number from 1 to 300');
}
const startupTimeout = startupSeconds * 1000;
const startupTimeoutMessage = `Chromium sandboxed startup timed out after ${startupSeconds} second${startupSeconds === 1 ? '' : 's'}`;
const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const config = JSON.parse(Buffer.concat(chunks));
const profile = await mkdtemp(join(tmpdir(), 'rb-render-'));
let chrome, closed, ws;

async function startup(signal, deadline) {
  while (performance.now() < deadline) {
    try {
      const contents = await readFile(join(profile, 'DevToolsActivePort'), { encoding: 'utf8', signal });
      const [port] = contents.split('\n');
      const host = 'http://127.0.0.1:' + port;
      const page = (await (await fetch(host + '/json/list', { signal })).json()).find(row => row.type === 'page');
      if (page) {
        const browser = await (await fetch(host + '/json/version', { signal })).json();
        return { browser, page };
      }
    } catch (error) {
      signal.throwIfAborted();
      if (error.code !== 'ENOENT' && !(error instanceof TypeError) && !(error instanceof SyntaxError)) throw error;
    }
    try {
      await delay(Math.min(100, Math.max(0, deadline - performance.now())), undefined, { signal });
    } catch (error) {
      signal.throwIfAborted();
      throw error;
    }
  }
  throw new Error(startupTimeoutMessage);
}

function observe(scale, textOverflowCategories) {
  const observations = {
    chapters: 1, viewport_overflow_chapters: 0, viewport_width_mismatch_chapters: 0,
    rendered_text_runs: 0, text_runs_under_12_css_px: 0, text_runs_clipped: 0,
    text_runs_local_scroll: 0, text_runs_outside_viewport: 0,
    requested_scale_text_runs: 0, applied_scale_text_runs: 0,
    visible_images: 0, broken_images: 0, images_missing_alt: 0, images_blank_alt: 0,
    images_nonblank_alt: 0, images_under_12_css_px: 0,
    images_under_quarter_intrinsic_width: 0, images_clipped: 0,
    images_local_scroll: 0, images_outside_viewport: 0,
    svg_images: 0, figures: 0, figures_with_caption: 0, mathml: 0,
    heading_tags: 0, heading_level_jumps: 0, table_tags: 0, tables_with_header_cells: 0,
    tables_with_caption: 0, tables_with_explicit_header_association: 0,
    chapters_with_root_language: 0, chapters_with_explicit_root_dir: 0,
    chapters_with_computed_rtl: 0, invalid_direction_attributes: 0,
  };
  const root = document.documentElement;
  const textOverflow = textOverflowCategories
    ? Object.fromEntries(textOverflowCategories.map(category => [category, 0])) : null;
  const body = document.body || root;
  const viewportOverflowX = getComputedStyle(root).overflowX === 'visible'
    ? getComputedStyle(body).overflowX : getComputedStyle(root).overflowX;
  const elements = [body, ...body.querySelectorAll('*')];
  const style = new Map(elements.map(el => [el, getComputedStyle(el)]));
  const sizes = new Map(elements.map(el => [el, parseFloat(style.get(el).fontSize)]));
  if (scale > 1) {
    for (const [el, size] of sizes) {
      if (size > 0) el.style.setProperty('font-size', size * scale + 'px', 'important');
    }
  }
  const width = root.clientWidth;
  const viewport = document.scrollingElement || root;
  observations.viewport_width_mismatch_chapters = Number(innerWidth !== window.expectedWidth);
  observations.viewport_overflow_chapters = Number(viewport.scrollWidth > width + 1);
  const rootLang = root.getAttribute('lang') || root.getAttributeNS('http://www.w3.org/XML/1998/namespace', 'lang');
  observations.chapters_with_root_language = Number(Boolean(rootLang?.trim()));
  observations.chapters_with_explicit_root_dir = Number(/^(ltr|rtl|auto)$/i.test(root.getAttribute('dir') || ''));
  observations.chapters_with_computed_rtl = Number(getComputedStyle(root).direction === 'rtl');

  const transformedSizes = new Map();
  function sizeRatio(el) {
    if (!el) return 1;
    if (transformedSizes.has(el)) return transformedSizes.get(el);
    const css = style.get(el) || getComputedStyle(el);
    const transform = new DOMMatrix(css.transform === 'none' ? undefined : css.transform);
    const scale = css.scale === 'none' ? [] : css.scale.split(' ').map(parseFloat);
    const ratio = Math.min(Math.hypot(transform.a, transform.b), Math.hypot(transform.c, transform.d))
      * Math.min(...scale.slice(0, 2), 1) * Number(css.zoom) * sizeRatio(el.parentElement);
    transformedSizes.set(el, ratio);
    return ratio;
  }

  const boxes = new Map();
  function box(el) {
    if (!boxes.has(el)) boxes.set(el, el.getBoundingClientRect());
    return boxes.get(el);
  }
  function bounds(rects, parent, kind) {
    let clipped = false;
    let local = false;
    let outside = false;
    for (const rect of rects) {
      let left = rect.left;
      let right = rect.right;
      for (let el = parent; el && el !== root; el = el.parentElement) {
        const css = style.get(el) || getComputedStyle(el);
        if (el === body && viewport === root && getComputedStyle(root).overflowX === 'visible') continue;
        if (css.overflowX === 'visible' && css.overflowY === 'visible') continue;
        const boundary = box(el);
        const x = boundary.left + el.clientLeft;
        const y = boundary.top + el.clientTop;
        const horizontal = left < x - 1 || right > x + el.clientWidth + 1;
        const vertical = rect.top < y - 1 || rect.bottom > y + el.clientHeight + 1;
        if (horizontal && /^(auto|scroll)$/.test(css.overflowX)) {
          local = true;
          left = Math.max(left, x);
          right = Math.min(right, x + el.clientWidth);
        }
        if (vertical && /^(auto|scroll)$/.test(css.overflowY)) local = true;
        if (horizontal && /^(hidden|clip)$/.test(css.overflowX)) {
          clipped = true;
          left = Math.max(left, x);
          right = Math.min(right, x + el.clientWidth);
        }
        if (vertical && /^(hidden|clip)$/.test(css.overflowY)) clipped = true;
      }
      outside ||= left < -1 || right > width + 1;
      if (outside && /^(hidden|clip)$/.test(viewportOverflowX)) clipped = true;
    }
    observations[kind + '_clipped'] += Number(clipped);
    observations[kind + '_local_scroll'] += Number(local);
    observations[kind + '_outside_viewport'] += Number(outside);
    return outside;
  }

  function textCategory(el, node) {
    if (el.closest('math')) return 'math';
    if (el.closest('pre, code, kbd, samp')) return 'code';
    if (el.closest('table')) return 'table';
    if (el.closest('h1, h2, h3, h4, h5, h6')) return 'heading';
    if (/(?:^|[\s(<])(?:https?:\/\/|ftp:\/\/|mailto:|www\.)[^\s<>]+/i.test(node.data)) return 'url';
    if (el.closest('a[href], a[xlink\\:href]')) return 'link';
    if (el.closest('figcaption')) return 'caption';
    if (el.closest('li, dt, dd')) return 'list_item';
    if (el.closest('svg')) return 'svg_text';
    return 'ordinary_text';
  }

  let previousHeading;
  function ownedCells(el, selector) {
    return [...el.querySelectorAll(selector)].filter(cell => cell.closest('table') === el);
  }

  for (const el of elements) {
    const tag = el.localName.toLowerCase();
    const css = style.get(el);
    const direction = el.getAttribute('dir');
    if (direction !== null && !/^(ltr|rtl|auto)$/i.test(direction)) observations.invalid_direction_attributes++;
    if (css.visibility !== 'visible' || css.display === 'none' || !el.getClientRects().length) continue;
    if (tag === 'img') {
      observations.visible_images++;
      if (!el.complete || !el.naturalWidth) observations.broken_images++;
      if (!el.hasAttribute('alt')) observations.images_missing_alt++;
      else if (!el.getAttribute('alt').trim()) observations.images_blank_alt++;
      else observations.images_nonblank_alt++;
      const rect = box(el);
      if (el.naturalWidth > 0 && Math.min(rect.width, rect.height) < 12) observations.images_under_12_css_px++;
      if (el.naturalWidth > 0 && rect.width < el.naturalWidth / 4) {
        observations.images_under_quarter_intrinsic_width++;
      }
      bounds([rect], el.parentElement, 'images');
    }
    if (tag === 'svg') observations.svg_images++;
    if (tag === 'figure') {
      observations.figures++;
      observations.figures_with_caption += Number(Boolean(el.querySelector(':scope > figcaption')));
    }
    if (tag === 'math') observations.mathml++;
    if (/^h[1-6]$/.test(tag)) {
      const level = Number(tag[1]);
      observations.heading_tags++;
      if (previousHeading && level > previousHeading + 1) observations.heading_level_jumps++;
      previousHeading = level;
    }
    if (tag === 'table') {
      observations.table_tags++;
      observations.tables_with_header_cells += Number(Boolean(ownedCells(el, 'th').length));
      observations.tables_with_caption += Number(Boolean(el.querySelector(':scope > caption')));
      const explicit = ownedCells(el, 'th[scope]').some(cell => /^(row|col|rowgroup|colgroup)$/i.test(cell.getAttribute('scope')))
        || ownedCells(el, 'td[headers], th[headers]').some(cell => {
          const ids = cell.getAttribute('headers').trim().split(/\s+/);
          return ids.every(id => document.getElementById(id)?.matches('th') && document.getElementById(id).closest('table') === el);
        });
      observations.tables_with_explicit_header_association += Number(explicit);
    }
    if (/^(script|style|title|textarea|template)$/.test(tag)) continue;
    for (const node of el.childNodes) {
      if (node.nodeType !== Node.TEXT_NODE || !node.data.trim()) continue;
      const range = new Range();
      range.selectNodeContents(node);
      const rects = [...range.getClientRects()].filter(rect => rect.width && rect.height);
      if (!rects.length) continue;
      observations.rendered_text_runs++;
      const size = parseFloat(css.fontSize);
      observations.text_runs_under_12_css_px += Number(size * sizeRatio(el) < 12);
      if (scale > 1 && sizes.get(el) > 0) {
        observations.requested_scale_text_runs++;
        observations.applied_scale_text_runs += Number(size + 0.05 >= scale * sizes.get(el));
      }
      if (bounds(rects, el, 'text_runs') && textOverflow) textOverflow[textCategory(el, node)]++;
    }
  }
  return { observations, textOverflow };
}

async function connect(signal, deadline) {
  const { browser, page } = await startup(signal, deadline);
  signal.throwIfAborted();
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason);
    signal.addEventListener('abort', abort, { once: true });
    ws.onopen = () => {
      signal.removeEventListener('abort', abort);
      resolve();
    };
    ws.onerror = () => {
      signal.removeEventListener('abort', abort);
      reject(new Error('Chromium DevTools connection failed'));
    };
  });
  signal.throwIfAborted();
  if (performance.now() >= deadline) throw new Error(startupTimeoutMessage);
  return browser;
}

const controller = new AbortController();
const deadline = performance.now() + startupTimeout;
const startupTimer = setTimeout(() => {
  controller.abort(new Error(startupTimeoutMessage));
}, startupTimeout);
try {
  chrome = spawn(config.chrome, [
    '--headless=new', '--remote-debugging-port=0', '--no-first-run',
    '--disable-background-networking', '--disable-extensions', '--disable-sync',
    '--disable-component-update', '--proxy-server=http://127.0.0.1:1',
    '--proxy-bypass-list=<-loopback>;' + new URL(config.origin).host,
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
    '--disable-dev-shm-usage', '--user-data-dir=' + profile, 'about:blank',
  ], { stdio: 'ignore' });
  closed = new Promise(resolve => chrome.once('close', resolve));
  chrome.on('error', error => {
    controller.abort(new Error('Chromium could not launch (' + (error.code || 'unknown error') + ')'));
  });
  chrome.once('exit', (code, signal) => {
    controller.abort(new Error('Chromium exited during sandboxed startup (' + (signal || 'exit code ' + code) + ')'));
  });
  const browser = await connect(controller.signal, deadline);
  clearTimeout(startupTimer);
  let sequence = 0;
  const pending = new Map();
  let navigation;
  function call(method, params = {}) {
    const id = ++sequence;
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => {
        pending.delete(id);
        reject(new Error(method + ' timed out'));
      }, 45000);
      pending.set(id, message => {
        clearTimeout(timeout);
        if (message.error) reject(new Error(method + ': ' + message.error.message));
        else resolve(message.result);
      });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }
  ws.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.id) {
      pending.get(message.id)?.(message);
      pending.delete(message.id);
    } else if (message.method === 'Fetch.requestPaused') {
      const { requestId, request, resourceType } = message.params;
      const local = request.url.startsWith(config.origin + '/');
      const allowed = local && (resourceType === 'Document'
        ? request.url === navigation
        : request.url.split('/')[3] === navigation?.split('/')[3]);
      call(allowed ? 'Fetch.continueRequest' : 'Fetch.failRequest',
        allowed ? { requestId } : { requestId, errorReason: 'BlockedByClient' }).catch(error => {
        console.error(error.message);
      });
    }
  };

  await call('Page.enable');
  await call('Network.enable');
  await call('Network.setCacheDisabled', { cacheDisabled: true });
  await call('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
  await call('Accessibility.enable');

  async function evaluate(expression) {
    const value = await call('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (value.exceptionDetails) throw new Error('Browser-side probe failed: ' + value.result.description);
    return value.result.value;
  }

  const result = { browser: browser.Browser, books: [] };
  for (const [bookIndex, chapters] of config.books.entries()) {
    const states = [];
    result.books.push(states);
    for (const [width, scale] of configurations) {
      await call('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });
      const counts = {};
      const textOverflow = config.attributeTextOverflow
        ? Object.fromEntries(textOverflowCategories.map(category => [category, 0])) : null;
      let capturedIssue = false;
      for (const [chapterIndex, url] of chapters.entries()) {
        navigation = url + '?probe=' + width + '-' + scale;
        const load = await call('Page.navigate', { url: navigation });
        if (load.errorText) throw new Error('Navigation failed: ' + load.errorText);
        for (let attempt = 0; attempt < 200; attempt++) {
          let loaded = false;
          try {
            loaded = await evaluate('location.href === ' + JSON.stringify(navigation) + ' && document.readyState === "complete"');
          } catch (error) {
            if (!error.message.includes('context')) throw error;
          }
          if (loaded) break;
          if (attempt === 199) throw new Error('EPUB spine load timed out');
          await new Promise(resolve => setTimeout(resolve, 50));
        }
        await evaluate(`(async () => {
          if (document.querySelector('parsererror')) throw new Error('XHTML parser error');
          window.expectedWidth = ${width};
          for (const image of document.images) image.loading = 'eager';
          await Promise.race([
            Promise.all([document.fonts.ready, ...Array.from(document.images, image => image.decode().catch(() => {}))]),
            new Promise(resolve => setTimeout(resolve, 5000)),
          ]);
        })()`);
        const { observations, textOverflow: chapterTextOverflow } = await evaluate(
          '(' + observe.toString() + ')(' + scale + ', ' + JSON.stringify(textOverflow && textOverflowCategories) + ')',
        );
        if (textOverflow) {
          for (const category of textOverflowCategories) textOverflow[category] += chapterTextOverflow[category];
        }
        const { nodes } = await call('Accessibility.getFullAXTree');
        for (const [key, roles] of Object.entries({
          links: ['link'], controls: ['button', 'checkbox', 'combobox', 'radio', 'searchbox',
            'slider', 'spinbutton', 'switch', 'textbox'],
          images: ['image', 'SvgRoot'], headings: ['heading'], tables: ['table'],
        })) {
          const matches = nodes.filter(node => !node.ignored && roles.includes(node.role?.value));
          observations['ax_' + key] = matches.length;
          observations['ax_' + key + '_unnamed'] = matches.filter(node => !node.name?.value?.trim()).length;
        }
        for (const [key, value] of Object.entries(observations)) counts[key] = (counts[key] || 0) + value;
        const issue = observations.viewport_overflow_chapters || observations.text_runs_clipped
          || observations.images_clipped;
        if (config.proof && (chapterIndex === 0 || (issue && !capturedIssue))) {
          capturedIssue ||= Boolean(issue);
          await mkdir(config.proof, { recursive: true });
          const { data } = await call('Page.captureScreenshot', { format: 'png' });
          await writeFile(join(config.proof, `book-${bookIndex + 1}-${width}-${scale}-chapter-${chapterIndex + 1}.png`), Buffer.from(data, 'base64'));
        }
      }
      const state = { width_css_px: width, height_css_px: height, font_scale: scale, counts };
      if (textOverflow) state.text_overflow_categories = textOverflow;
      states.push(state);
    }
  }
  console.log(JSON.stringify(result));
} finally {
  clearTimeout(startupTimer);
  ws?.close();
  if (chrome?.pid && chrome.exitCode === null && chrome.signalCode === null) {
    chrome.kill('SIGTERM');
    await Promise.race([closed, delay(2000, undefined, { ref: false })]);
    if (chrome.exitCode === null && chrome.signalCode === null) {
      chrome.kill('SIGKILL');
      await closed;
    }
  }
  // Chromium helpers may finish writing profile files after the main process exits.
  await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
}
