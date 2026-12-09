/**
 * Regression guards for the tech-site-polish-batch acceptance criteria.
 *
 * These assert properties of the *built* output rather than of source, because
 * every defect this batch fixed was invisible in source and only observable in
 * the rendered page:
 *
 *  - AC1: 38 of 216 docs pages rendered two <h1> elements, usually with
 *         different text, because the generator stripped the body H1 only on
 *         the frontmatter-injection path.
 *  - AC3: 46 guides authored a `summary:` that reached no rendered page.
 *  - AC8: markdown tables scrolled horizontally without being focusable.
 *
 * When the build is absent these SKIP rather than pass. An early `return` in a
 * vitest body reports green for a test that asserted nothing, which is worse
 * than useless for a regression guard — it reads as coverage that isn't there.
 *
 * Requires the full build:
 *   python tools/build-site.py
 *   npm run build --prefix web && npm run build --prefix docs-site
 */
import { describe, it, expect } from 'vitest';
import { readFileSync, existsSync, readdirSync, statSync } from 'node:fs';
import { join, relative, basename } from 'node:path';
import { execFileSync } from 'node:child_process';
import { JSDOM } from 'jsdom';

const REPO_ROOT = join(__dirname, '../../..');
const BUILD_ROOT = join(REPO_ROOT, 'build');
const DOCS_ROOT = join(BUILD_ROOT, 'docs');
const GUIDES_SRC = join(REPO_ROOT, 'guides');
const DOCS_BASE_PATH = '/agent-ready-repo/docs/';
const DOCS_HOME = join(DOCS_ROOT, 'index.html');
const NOW_PAGE = join(BUILD_ROOT, 'now', 'index.html');
const NOW_PROJECTION = join(REPO_ROOT, 'web/src/lib/now-highlights.generated.json');
const SHARED_CHROME_PROJECTION = join(REPO_ROOT, 'web/src/lib/shared-chrome.generated.json');
const DOCS_SHARED_CHROME_PROJECTION = join(REPO_ROOT, 'docs-site/src/shared-chrome.generated.json');
const NESTED_GUIDE = join(DOCS_ROOT, 'guides/core/how-to/start-a-project/index.html');
const CORE_START_WORK_GUIDE = join(
  DOCS_ROOT,
  'guides/core/how-to/start-or-remember-work/index.html'
);

/**
 * spec/catalogue-wave6-technical-docs-ia AC-0003: the 21 pages the former
 * Author (12) and Catalogue System (9) tabs linked, taken from
 * docs-site/astro.config.ts at d714ab829. Each must stay reachable from the
 * Build a Catalogue sidebar.
 */
const FORMER_AUTHOR_AND_CATALOGUE_SYSTEM_URLS = [
  `${DOCS_BASE_PATH}guides/_shared/how-to/author-a-skill/`,
  `${DOCS_BASE_PATH}guides/catalogue-curation/tutorials/your-first-subagent/`,
  `${DOCS_BASE_PATH}guides/_shared/how-to/build-an-org-stack-pack/`,
  `${DOCS_BASE_PATH}guides/_shared/how-to/design-a-profile/`,
  `${DOCS_BASE_PATH}guides/_shared/how-to/pack-journey-authoring/`,
  `${DOCS_BASE_PATH}guides/credential-brokers/how-to/add-a-credentialed-skill/`,
  `${DOCS_BASE_PATH}guides/_shared/reference/pack-config-api/`,
  `${DOCS_BASE_PATH}guides/_shared/reference/skill-authoring-standards/`,
  `${DOCS_BASE_PATH}guides/_shared/reference/skill-script-conventions/`,
  `${DOCS_BASE_PATH}guides/_shared/reference/skill-ux-patterns/`,
  `${DOCS_BASE_PATH}guides/_shared/reference/catalogue-authoring-standards/`,
  `${DOCS_BASE_PATH}guides/credential-brokers/reference/credentialed-skill-walkthrough/`,
  `${DOCS_BASE_PATH}guides/_shared/how-to/create-a-catalogue/`,
  `${DOCS_BASE_PATH}guides/_reference/catalogue-format/`,
  `${DOCS_BASE_PATH}guides/_shared/how-to/configure-catalogue-enterprise-distribution/`,
  `${DOCS_BASE_PATH}guides/_shared/how-to/create-a-self-hosted-catalogue/`,
  `${DOCS_BASE_PATH}guides/_shared/how-to/roll-out-agent-ready-repo-across-an-enterprise/`,
  `${DOCS_BASE_PATH}guides/catalogue-curation/how-to/survey-a-repo/`,
  `${DOCS_BASE_PATH}guides/_shared/reference/catalogue-ci-contract/`,
  `${DOCS_BASE_PATH}guides/_shared/reference/artifactory-catalogue-distribution/`,
  `${DOCS_BASE_PATH}guides/catalogue-curation/reference/ledger-and-guard/`,
];

/**
 * spec/site-shared-chrome AC7, for one emitted shared-chrome link.
 *
 * Factored out because it was previously applied only to the footers, so a
 * header or docs-band link could have carried `target="_blank"`, an
 * external-only `rel`, or a stray glyph and still passed. AC7 is a property of
 * every shared-chrome link, not of the surfaces someone remembered.
 *
 * Asserted semantically rather than by class name: marketing and docs each hide
 * the "external" word with their own CSS, and requiring a shared class here
 * would mandate exactly the shared CSS AC10 forbids.
 */
function expectSharedChromeLinkContract(
  link: HTMLAnchorElement,
  expected: { label: string; target: string; kind: string },
  base: string,
  where: string
): void {
  expect(link.getAttribute('href'), `${where}: href`).toBe(
    expected.kind === 'internal' ? `${base}${expected.target}` : expected.target
  );
  // Same tab, and no external-only relationship metadata — on internal AND
  // external links: GitHub and PyPI are external but still open in the same tab.
  expect(link.getAttribute('target'), `${where}: must open in the same tab`).toBeNull();
  expect(link.hasAttribute('rel'), `${where}: must carry no rel`).toBe(false);

  const glyph = link.querySelector('[aria-hidden="true"]');
  const accessibleName = [...link.childNodes]
    .filter((node) => !(node as Element).getAttribute?.('aria-hidden'))
    .map((node) => node.textContent)
    .join('')
    .replace(/\s+/g, ' ')
    .trim();
  if (expected.kind === 'external') {
    expect(glyph?.textContent?.trim(), `${where}: aria-hidden glyph`).toBe('↗');
    expect(accessibleName, `${where}: accessible name`).toBe(`${expected.label} external`);
  } else {
    expect(link.textContent?.includes('↗'), `${where}: no external glyph`).toBe(false);
    expect(accessibleName, `${where}: accessible name`).toBe(expected.label);
  }
}

function walk(dir: string, match: (name: string) => boolean, out: string[] = []): string[] {
  if (!existsSync(dir)) return out;
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) walk(full, match, out);
    else if (match(entry)) out.push(full);
  }
  return out;
}

/**
 * Budget for the whole-site scans.
 *
 * These parse every one of ~217 built pages, so they are nowhere near vitest's
 * 5s default: 2.9-4.4s on an idle CI runner and 18.5s on a loaded developer
 * machine. Leaving them on the default passed CI by luck and would have flaked
 * the first time a runner was contended. 60s matches fixture-axe.test.ts.
 */
const SCAN_TIMEOUT_MS = 60_000;

const docsPages = walk(DOCS_ROOT, (n) => n === 'index.html');
const homePage = join(BUILD_ROOT, 'index.html');

const docsBuilt = docsPages.length > 0;
const webBuilt = existsSync(homePage);

/** Full document parse. Use only for the handful of targeted page assertions. */
function doc(path: string): Document {
  return new JSDOM(readFileSync(path, 'utf8')).window.document;
}

/**
 * Parse just the <main> element of a page.
 *
 * Constructing 216 full JSDOM windows exhausts the worker; a DocumentFragment
 * carries no window, so the bulk scans stay structural (real selectors, not
 * regexes over markup) without the memory cost. The slice is a plain string
 * operation — the parsing is still done by jsdom.
 */
function mainFragment(path: string): DocumentFragment {
  const html = readFileSync(path, 'utf8');
  const start = html.search(/<main[\s>]/i);
  const end = html.lastIndexOf('</main>');
  const inner = start !== -1 && end !== -1 ? html.slice(start, end + 7) : html;
  return JSDOM.fragment(inner);
}

function builtDocsPage(href: string): string | undefined {
  const pathname = new URL(href, 'https://example.test').pathname;
  if (!pathname.startsWith(DOCS_BASE_PATH)) return undefined;
  const slug = decodeURIComponent(pathname.slice(DOCS_BASE_PATH.length)).replace(/\/$/, '');
  return join(DOCS_ROOT, slug, 'index.html');
}

/**
 * Source guides that declare a `summary:`, mapped to {summary, built page}.
 *
 * The public path is the source path unless the guide declares a `slug:`
 * override (contracts/guide.schema.json) — four atlassian guides do, and
 * deriving the path from the filename alone silently misses them.
 */
function declaredSummaries(): Map<string, { summary: string; page: string }> {
  const out = new Map<string, { summary: string; page: string }>();
  for (const file of walk(GUIDES_SRC, (n) => n.endsWith('.md'))) {
    const text = readFileSync(file, 'utf8');
    if (!text.startsWith('---')) continue;
    const end = text.indexOf('\n---', 3);
    if (end === -1) continue;
    const fm = text.slice(3, end);
    // Single-line scalars only — no guide uses folded or wrapped forms for
    // these two keys, and tools/lint-guide-titles.py owns the general case.
    const summary = fm.match(/^summary:[ \t]*(.+?)[ \t]*$/m)?.[1];
    if (!summary) continue;
    const unquote = (s: string) => s.replace(/^["']|["']$/g, '').trim();
    const slugOverride = fm.match(/^slug:[ \t]*(.+?)[ \t]*$/m)?.[1];
    const srcRel = relative(GUIDES_SRC, file);
    const slug = slugOverride
      ? unquote(slugOverride) // already starts with 'guides/'
      : join('guides', srcRel.replace(/\.md$/, '').replace(/(^|\/)README$/, ''));
    const value = unquote(summary);
    if (value) out.set(srcRel, { summary: value, page: join(DOCS_ROOT, slug, 'index.html') });
  }
  return out;
}

function builtGuidePage(sourcePath: string): string {
  const source = join(REPO_ROOT, sourcePath);
  const text = readFileSync(source, 'utf8');
  const frontmatterEnd = text.startsWith('---') ? text.indexOf('\n---', 3) : -1;
  const frontmatter = frontmatterEnd === -1 ? '' : text.slice(3, frontmatterEnd);
  const slugOverride = frontmatter.match(/^slug:[ \t]*(.+?)[ \t]*$/m)?.[1];
  const unquote = (value: string) => value.replace(/^["']|["']$/g, '').trim();
  const sourceRelative = relative(GUIDES_SRC, source);
  const slug = slugOverride
    ? unquote(slugOverride)
    : join(
        'guides',
        sourceRelative.replace(/\.md$/, '').replace(/(^|\/)README$/, '')
      ).toLowerCase();
  return join(DOCS_ROOT, slug, 'index.html');
}

function normalizedText(value: string | null | undefined): string {
  return (value ?? '')
    .replace(/[“”]/g, '"')
    .replace(/[‘’]/g, "'")
    .replace(/\s+/g, ' ')
    .trim();
}

const ASIDE_TYPES = ['note', 'tip', 'caution', 'danger'] as const;
type AsideType = (typeof ASIDE_TYPES)[number];

interface SourceCallouts {
  /** Contiguous runs of lines opening with `>` at column 0, outside a fence. */
  blockquotes: number;
  asides: Record<AsideType, number>;
}

/**
 * Count a guide's callouts from its own source.
 *
 * The expectation for a built page is derived here rather than read from the
 * 2026 conversion ledger: that ledger is frozen history, so comparing it to a
 * living tree made an ordinary prose edit redden this suite.
 */
function sourceCallouts(sourcePath: string): SourceCallouts {
  const lines = readFileSync(join(REPO_ROOT, sourcePath), 'utf8').split('\n');
  let fence: { marker: string; length: number } | undefined;
  let inAside = false;
  let inBlockquote = false;
  const callouts: SourceCallouts = {
    blockquotes: 0,
    asides: { note: 0, tip: 0, caution: 0, danger: 0 },
  };
  for (const line of lines) {
    const opening = line.match(/^ {0,3}(`{3,}|~{3,})/);
    if (!fence && opening) {
      fence = { marker: opening[1][0], length: opening[1].length };
      inBlockquote = false;
      continue;
    }
    if (fence) {
      const closing = new RegExp(`^ {0,3}${fence.marker}{${fence.length},}\\s*$`);
      if (closing.test(line)) fence = undefined;
      continue;
    }

    const aside = line.match(/^:::(note|tip|caution|danger)(?:\[[^\]]+\])?\s*$/);
    if (!inAside && aside) {
      callouts.asides[aside[1] as AsideType] += 1;
      inAside = true;
      inBlockquote = false;
      continue;
    }
    if (inAside) {
      // A quoted line inside an aside body renders as a <blockquote> nested in
      // the aside, and the built-side comparison filters those out — counting
      // it here would redden the suite for a guide with no defect.
      if (line.trimEnd() === ':::') inAside = false;
      continue;
    }

    if (line.startsWith('>')) {
      if (!inBlockquote) callouts.blockquotes += 1;
      inBlockquote = true;
      continue;
    }
    inBlockquote = false;
  }
  return callouts;
}

describe.skipIf(!docsBuilt)('built docs output', () => {
  it('AC1: no page renders more than one <h1>', () => {
    const offenders = docsPages
      .map((p) => ({
        page: relative(DOCS_ROOT, p),
        count: mainFragment(p).querySelectorAll('h1').length,
      }))
      .filter((r) => r.count > 1);
    expect(offenders, `pages with multiple <h1>: ${JSON.stringify(offenders)}`).toEqual([]);
  }, SCAN_TIMEOUT_MS);

  it('AC3: every guide declaring a summary publishes it as meta description and deck', () => {
    const declared = declaredSummaries();
    expect(declared.size, 'no guides declare summary: — check the source path').toBeGreaterThan(0);

    const missing: string[] = [];
    for (const [srcRel, { summary, page }] of declared) {
      if (!existsSync(page)) {
        missing.push(`${srcRel}: no built page at ${relative(DOCS_ROOT, page)}`);
        continue;
      }
      const d = doc(page);
      const meta = d.querySelector('meta[name="description"]')?.getAttribute('content')?.trim();
      const deck = d.querySelector('.page-deck')?.textContent?.trim();
      if (meta !== summary) missing.push(`${srcRel}: meta description is "${meta}"`);
      else if (deck !== summary) missing.push(`${srcRel}: deck is "${deck}"`);
    }
    expect(missing, `summary did not reach the page:\n${missing.join('\n')}`).toEqual([]);
  }, SCAN_TIMEOUT_MS);

  it('AC8: every markdown table sits in a focusable scroll region', () => {
    const offenders: string[] = [];
    for (const p of docsPages) {
      const frag = mainFragment(p);
      const tables = frag.querySelectorAll('table').length;
      const wrapped = frag.querySelectorAll(
        '.table-scroll[tabindex="0"][role="region"] > table'
      ).length;
      if (tables !== wrapped) {
        offenders.push(`${relative(DOCS_ROOT, p)} (${wrapped}/${tables} wrapped)`);
      }
    }
    expect(offenders, `unwrapped tables: ${offenders.join(', ')}`).toEqual([]);
  }, SCAN_TIMEOUT_MS);

  /**
   * The remark half of the same claim AC8 makes about rehype.
   *
   * `remarkMermaid` in docs-site/astro.config.ts replaces every ```mermaid fence
   * with a `.mermaid-diagram[data-mermaid]` placeholder before Expressive Code
   * sees it. Whether astro's configured processor actually RUNS that plugin is
   * observable only here: not from the plugin, not from the config file, and not
   * from any unit surface. A `unified({...})` wrapper was silently ignored on
   * this site once already, and nothing noticed — because until now no published
   * page carried a mermaid fence, so there was no output to be wrong.
   *
   * The corpus assertion is the load-bearing half. The per-element loop is
   * vacuously satisfied by an empty corpus, which is exactly the state that let
   * the original defect ship.
   */
  it('the remark mermaid plugin reaches the emitted site', () => {
    const found: string[] = [];
    const sourceless: string[] = [];
    const unhandled: string[] = [];
    const noCaption: string[] = [];
    for (const p of docsPages) {
      const where = relative(DOCS_ROOT, p);
      const frag = mainFragment(p);
      for (const el of frag.querySelectorAll('.mermaid-diagram')) {
        found.push(where);
        const raw = el.getAttribute('data-mermaid');
        if (!raw || !decodeURIComponent(raw).trim()) sourceless.push(where);
        // A diagram that names nothing is thirteen unordered strings to a
        // screen reader. mermaid renders `accDescr:` into the SVG, but the SVG
        // only exists once scripts run — so the durable, always-present naming
        // is the author's caption, and that is what is asserted here.
        const caption = el.nextElementSibling;
        if (!caption?.querySelector('em')?.textContent?.trim()) noCaption.push(where);
      }
      // A fence that reached the code renderer is the *original* defect's
      // signature, and it is not the same failure as emitting no placeholder:
      // a half-run pipeline could do both at once.
      if (frag.querySelector('[data-language="mermaid"], .language-mermaid')) {
        unhandled.push(where);
      }
    }
    expect(
      sourceless,
      `.mermaid-diagram placeholders carrying no source: ${sourceless.join(', ')}`
    ).toEqual([]);
    expect(
      unhandled,
      `mermaid fences rendered as code blocks — remarkMermaid did not run on ` +
        `these pages: ${unhandled.join(', ')}`
    ).toEqual([]);
    expect(
      noCaption,
      `.mermaid-diagram with no italic caption immediately after it — the ` +
        `diagram has no reading for a screen reader or a scriptless client ` +
        `on: ${noCaption.join(', ')}`
    ).toEqual([]);
    expect(
      found.length,
      'no .mermaid-diagram placeholder anywhere in build/docs. Either the ' +
        'published corpus lost its last mermaid fence — in which case this ' +
        'plugin is unverifiable again and that is the thing to fix — or ' +
        "astro is not running remarkMermaid, which is docs-site/astro.config.ts's " +
        'recorded historical defect repeating.'
    ).toBeGreaterThan(0);
  }, SCAN_TIMEOUT_MS);

  it('workflow-page contract: Core start-work guide opens with the usable route', () => {
    expect(existsSync(CORE_START_WORK_GUIDE)).toBe(true);
    const d = doc(CORE_START_WORK_GUIDE);
    const main = d.querySelector('main')!;
    const text = normalizedText(main.textContent);
    const position = (needle: string) => {
      const index = text.indexOf(needle);
      expect(index, `missing: ${needle}`).toBeGreaterThanOrEqual(0);
      return index;
    };

    expect(d.querySelector('h1')?.textContent?.trim()).toBe('Start a software change');
    expect(d.querySelectorAll('h1')).toHaveLength(1);

    const prompt = position('Start work on adding export retention controls');
    const coreStep1 = position("Reads your request and the repository's current work state");
    const coreStep2 = position('Chooses the shortest safe route');
    const coreStep3 = position('Starts the next workflow only after any required artifact');
    const shapingFork = position('If the user, problem, outcome, or solution direction is still open');
    const shapingSequence = position('frames the intent, explores options when the direction is open');
    const humanBoundary = position('commits the shaped result to build');
    const resultExample = position('docs/specs/export-retention/spec.md');
    const completionSignal = position('This step is done when Core has either started the build loop');
    const nextAction = position('dispatch.py');
    const deepReference = position('State and skill reference');

    expect(prompt).toBeLessThan(coreStep1);
    expect(coreStep1).toBeLessThan(coreStep2);
    expect(coreStep2).toBeLessThan(coreStep3);
    expect(coreStep3).toBeLessThan(shapingFork);
    expect(shapingFork).toBeLessThan(shapingSequence);
    expect(shapingSequence).toBeLessThan(humanBoundary);
    expect(humanBoundary).toBeLessThan(resultExample);
    expect(resultExample).toBeLessThan(completionSignal);
    expect(completionSignal).toBeLessThan(nextAction);
    expect(nextAction).toBeLessThan(deepReference);

    const links = [...main.querySelectorAll<HTMLAnchorElement>('a[href]')].map((link) =>
      link.getAttribute('href')
    );
    expect(links).toContain(
      `${DOCS_BASE_PATH}guides/product-engineering/how-to/shape-a-feature-intent/`
    );
    expect(links).toContain(
      `${DOCS_BASE_PATH}guides/core/reference/work-intake-routing-and-lifecycle/`
    );
  });

  // spec/docs-site-rail-shell AC7.
  it('AC7: the docs home is the Intro with install commands for each host', () => {
    const d = doc(DOCS_HOME);
    expect(d.querySelector('h1#_top')?.textContent?.trim()).toBe('Intro');
    for (const group of d.querySelectorAll('starlight-tabs')) {
      const tabs = [...group.querySelectorAll('[role="tab"]')].map((t) => t.textContent?.trim());
      expect(tabs).toEqual(['agentbundle', 'Claude plugin', 'Codex or VS Code']);
    }
    const code = [...d.querySelectorAll('main pre')].map((pre) => pre.textContent ?? '').join('\n');
    expect(code).toContain('agentbundle install --pack core');
    expect(code).toContain('claude plugin install');
    expect(code).toContain('codex plugin add architect@agent-ready-repo');
    expect(code).toContain('/plugin install architect@agent-ready-repo');
    const headings = [...d.querySelectorAll('main h2')].map((h) => h.textContent?.trim());
    expect(headings).toContain('Install');
    expect(headings).toContain('Make your first request');
    const cards = [...d.querySelectorAll('main .sl-link-card a')].map((a) => a.getAttribute('href'));
    expect(cards).toContain(`${DOCS_BASE_PATH}guides/_shared/explanation/the-operating-model/`);
    expect(cards).toContain(`${DOCS_BASE_PATH}packs/`);
    expect(d.querySelector('.docs-hub__primary, .docs-hub__supporting')).toBeNull();
  });

  // spec/catalogue-wave6-technical-docs-ia AC-0008.
  it('AC-0008: the docs home offers two routes before Install', () => {
    const d = doc(DOCS_HOME);
    const cards = [...d.querySelectorAll<HTMLAnchorElement>('.sl-link-card a')];
    const hrefs = cards.map((a) => a.getAttribute('href'));
    const build = `${DOCS_BASE_PATH}guides/_shared/how-to/create-a-catalogue/`;
    expect(hrefs).toContain('#install');
    expect(hrefs).toContain(build);
    const install = [...d.querySelectorAll('main h2')].find((h) => h.textContent?.trim() === 'Install')!;
    expect(install).toBeTruthy();
    const before = Node.DOCUMENT_POSITION_FOLLOWING;
    for (const href of ['#install', build]) {
      const card = cards.find((a) => a.getAttribute('href') === href)!;
      expect(card.compareDocumentPosition(install) & before, `${href} card precedes Install`).toBeTruthy();
    }
  });

  /** The rendered sidebar's links, excluding the phone-only tab row. */
  const sidebarLinks = (d: Document) =>
    [...d.querySelectorAll<HTMLAnchorElement>('nav.sidebar .rail-nav a[href]')].map((a) => ({
      href: a.getAttribute('href')!,
      label: a.textContent?.trim() ?? '',
      current: a.getAttribute('aria-current') === 'page',
    }));
  const page = (slug: string) => join(DOCS_ROOT, slug, 'index.html');
  const AUTHOR_PAGE = page('guides/_shared/how-to/author-a-skill');
  const CLI_PAGE = page('guides/_shared/how-to/install-agentbundle');
  const UNLISTED_PAGE = page('guides/core/explanation/token-economy');

  // spec/docs-site-rail-shell AC1.
  it('AC1: every docs page has one top bar with the docs tabs and no product strip', () => {
    for (const path of [DOCS_HOME, NESTED_GUIDE, AUTHOR_PAGE, CLI_PAGE, UNLISTED_PAGE]) {
      const d = doc(path);
      const tabNavs = d.querySelectorAll('header nav[aria-label="Documentation sections"]');
      expect(tabNavs.length, path).toBe(1);
      const tabs = [...tabNavs[0].querySelectorAll('a')];
      expect(tabs.map((a) => a.textContent?.trim()), path).toEqual([
        'Docs', 'CLI', 'Packs', 'Build a Catalogue',
      ]);
      expect(tabs.filter((a) => a.getAttribute('aria-current') === 'true').length, path).toBe(1);
      expect(d.querySelectorAll('header site-search').length, path).toBe(1);
      expect(d.querySelectorAll('header a[href*="github.com"]').length, path).toBe(1);
      expect(d.querySelectorAll('header .rail-theme').length, path).toBe(1);
      expect(
        d.querySelector('nav[aria-label="Product orientation"], nav[aria-label="Product navigation"]'),
        path
      ).toBeNull();
    }
    const current = (path: string) =>
      doc(path).querySelector('header nav[aria-label="Documentation sections"] [aria-current="true"]')
        ?.textContent?.trim();
    expect(current(NESTED_GUIDE)).toBe('Docs');
    expect(current(AUTHOR_PAGE)).toBe('Build a Catalogue');
    expect(current(CLI_PAGE)).toBe('CLI');
    expect(current(UNLISTED_PAGE)).toBe('Docs');
  });

  // spec/docs-site-rail-shell AC3.
  it('AC3: the sidebar holds only the current tab, with the current page marked', () => {
    const docsTab = sidebarLinks(doc(NESTED_GUIDE));
    const buildTab = sidebarLinks(doc(AUTHOR_PAGE));
    expect(docsTab.filter((l) => l.current).map((l) => l.href)).toEqual([
      `${DOCS_BASE_PATH}guides/core/how-to/start-a-project/`,
    ]);
    expect(buildTab.filter((l) => l.current).map((l) => l.href)).toEqual([
      `${DOCS_BASE_PATH}guides/_shared/how-to/author-a-skill/`,
    ]);
    const docsHrefs = new Set(docsTab.map((l) => l.href));
    expect(buildTab.some((l) => docsHrefs.has(l.href)), 'tabs share no links').toBe(false);
    // Same tab, same list, wherever you stand in it.
    expect(sidebarLinks(doc(DOCS_HOME)).map((l) => l.href)).toEqual(docsTab.map((l) => l.href));
    // A page in no tab falls back to the Docs tab with nothing current.
    const unlisted = sidebarLinks(doc(UNLISTED_PAGE));
    expect(unlisted.map((l) => l.href)).toEqual(docsTab.map((l) => l.href));
    expect(unlisted.some((l) => l.current)).toBe(false);
    // The current page's group is open.
    const currentLink = doc(NESTED_GUIDE).querySelector('nav.sidebar .rail-nav a[aria-current="page"]');
    expect(currentLink?.closest('details')?.hasAttribute('open')).toBe(true);
    // The phone menu repeats the tabs.
    expect(
      [...doc(NESTED_GUIDE).querySelectorAll('nav.sidebar .rail-tabs--menu a')].map((a) => a.textContent?.trim())
    ).toEqual(['Docs', 'CLI', 'Packs', 'Build a Catalogue']);
  });

  // The generated `latest/` redirect stubs, which carry no sidebar. Keyed on the
  // known paths, not on page text: a page that merely mentions a refresh must
  // still be asserted.
  const REDIRECT_STUBS = new Set(['/agent-ready-repo/docs/spec/catalogue/latest/']);
  const isRedirectStub = (href: string): boolean => REDIRECT_STUBS.has(href);

  // spec/catalogue-wave6-technical-docs-ia AC-0003 and AC-0004.
  it('AC-0003/AC-0004: Build a Catalogue keeps all 21 former links and shares none with other tabs', () => {
    const hrefs = sidebarLinks(doc(AUTHOR_PAGE)).map((l) => l.href);
    const missing = FORMER_AUTHOR_AND_CATALOGUE_SYSTEM_URLS.filter((u) => !hrefs.includes(u));
    expect(FORMER_AUTHOR_AND_CATALOGUE_SYSTEM_URLS.length).toBe(21);
    expect(missing, 'former links missing from the sidebar').toEqual([]);
    const own = new Set(hrefs);
    for (const [name, path] of [
      ['Docs', NESTED_GUIDE],
      ['CLI', CLI_PAGE],
      ['Packs', join(DOCS_ROOT, 'packs/index.html')],
    ] as const) {
      const shared = sidebarLinks(doc(path)).map((l) => l.href).filter((h) => own.has(h));
      expect(shared, `Build a Catalogue shares links with ${name}`).toEqual([]);
    }
  });

  // spec/catalogue-wave6-technical-docs-ia AC-0006.
  it('AC-0006: every Build a Catalogue page carries the two fragment links exactly', () => {
    const failures: string[] = [];
    const pages = sidebarLinks(doc(AUTHOR_PAGE)).filter((l) => !l.href.includes('#'));
    expect(pages.length).toBeGreaterThan(0);
    for (const { href } of pages) {
      const built = builtDocsPage(href);
      if (!built || !existsSync(built)) {
        failures.push(`${href}: no built page`);
        continue;
      }
      // The specification's `latest/` entry is a redirect stub, which has no sidebar.
      if (isRedirectStub(href)) continue;
      const links = sidebarLinks(doc(built));
      const optional = links.find((l) => l.label === 'Optional pack integrations')?.href;
      const pkg = links.find((l) => l.label === 'Package a release')?.href;
      if (!optional?.endsWith('#11-optional-pack-integrations')) failures.push(`${href}: optional=${optional}`);
      if (!pkg?.endsWith('#agentbundle-catalogue-package')) failures.push(`${href}: package=${pkg}`);
    }
    expect(failures, `fragment link drift:\n${failures.join('\n')}`).toEqual([]);
  }, SCAN_TIMEOUT_MS);

  // spec/docs-site-rail-shell AC4.
  it('AC4: the Docs tab runs Intro, the Operating model group, then the five stages', () => {
    const d = doc(NESTED_GUIDE);
    const top = [...d.querySelectorAll('nav.sidebar .rail-nav > li > a')].map((a) => a.textContent?.trim());
    expect(top).toEqual(['Intro']);
    const [model, ...stages] = [...d.querySelectorAll<HTMLElement>('nav.sidebar .rail-nav > li.rail-group')];
    expect(model?.querySelector('.rail-group__label')?.textContent?.trim()).toBe('Operating model');
    expect(model?.dataset.stage).toBeUndefined();
    expect([...(model?.querySelectorAll('.rail-line a') ?? [])].map((a) => a.textContent?.trim())).toEqual([
      'Overview',
      'Detailed model',
    ]);
    expect(stages.map((g) => g.dataset.stage)).toEqual(['setup', 'decide', 'shape', 'build', 'ship']);
  });

  it('AC4: the Packs tab opens with About packs and Skills by job, then every pack in label order', () => {
    const d = doc(join(DOCS_ROOT, 'packs', 'index.html'));
    const links = [...d.querySelectorAll<HTMLAnchorElement>('nav.sidebar .rail-nav a')];
    expect(links[0]?.textContent?.trim()).toBe('About packs');
    expect(links[1]?.textContent?.trim()).toBe('Skills by job');
    const packLinks = links.slice(2);
    const labels = packLinks.map((a) => a.textContent?.trim() ?? '');
    expect(labels).toEqual([...labels].sort((a, b) => a.localeCompare(b)));
    const packPages = readdirSync(join(DOCS_ROOT, 'packs'), { withFileTypes: true })
      .filter((e) => e.isDirectory() && e.name !== 'skills' && existsSync(join(DOCS_ROOT, 'packs', e.name, 'index.html')))
      .map((e) => `${DOCS_BASE_PATH}packs/${e.name}/`);
    expect(new Set(packLinks.map((a) => a.getAttribute('href')))).toEqual(new Set(packPages));
  });

  // spec/docs-site-rail-shell AC5.
  it('AC5: stage pages carry a stage chip; every other titled non-home page one breadcrumb', () => {
    const chip = doc(NESTED_GUIDE).querySelector<HTMLElement>('main .rail-chip');
    expect(chip?.textContent?.trim()).toBe('Set up a repository');
    expect(chip?.dataset.stage).toBe('setup');
    const failures: string[] = [];
    for (const path of docsPages) {
      const frag = mainFragment(path);
      if (!frag.querySelector('h1#_top')) continue;
      const chips = frag.querySelectorAll('.rail-chip').length;
      const crumbs = frag.querySelectorAll('nav[aria-label="Breadcrumb"]').length;
      if (path === DOCS_HOME) {
        if (chips + crumbs !== 0) failures.push('index.html: unexpected wayfinding row');
      } else if (chips + crumbs !== 1) {
        failures.push(`${relative(DOCS_ROOT, path)}: ${chips} chips, ${crumbs} breadcrumbs`);
      }
    }
    expect(failures, `wayfinding row drift:\n${failures.join('\n')}`).toEqual([]);
  }, SCAN_TIMEOUT_MS);

  // spec/docs-site-rail-shell AC6.
  it('AC6: previous and next stay inside the current tab', () => {
    const failures: string[] = [];
    for (const sample of [NESTED_GUIDE, AUTHOR_PAGE, CLI_PAGE]) {
      // Fragment entries are sidebar-only: pagination skips them.
      const ordered = sidebarLinks(doc(sample)).map((l) => l.href).filter((h) => !h.includes('#'));
      for (const [index, href] of ordered.entries()) {
        const built = builtDocsPage(href);
        if (!built || !existsSync(built)) {
          failures.push(`${href}: listed in a tab but no built page`);
          continue;
        }
        if (isRedirectStub(href)) continue;
        const frag = mainFragment(built);
        const prev = frag.querySelector('a[rel="prev"]')?.getAttribute('href');
        const next = frag.querySelector('a[rel="next"]')?.getAttribute('href');
        if (prev?.includes('#') || next?.includes('#')) failures.push(`${href}: pagination points at a fragment`);
        if (prev !== ordered[index - 1] || next !== ordered[index + 1]) {
          failures.push(`${href}: prev=${prev} (expected ${ordered[index - 1]}), next=${next} (expected ${ordered[index + 1]})`);
        }
      }
    }
    const unlisted = mainFragment(UNLISTED_PAGE);
    if (unlisted.querySelector('a[rel="prev"], a[rel="next"]')) failures.push('unlisted page paginates');
    expect(failures, `pagination drift:\n${failures.join('\n')}`).toEqual([]);
  }, SCAN_TIMEOUT_MS);

  // Pinned to one many-table page. skipIf, not an early return: a return
  // reports a green pass for a test that asserted nothing — the shape this
  // file's header warns about.
  const MANY_TABLES = join(DOCS_ROOT, 'guides/_shared/reference/agentbundle/index.html');
  it.skipIf(!existsSync(MANY_TABLES))(
    'AC8: scroll regions are distinguishable to a screen reader',
    () => {
      const labels = [...doc(MANY_TABLES).querySelectorAll('.table-scroll')].map((el) =>
        el.getAttribute('aria-label')
      );
      expect(labels.length).toBeGreaterThan(1);
      expect(new Set(labels).size, `duplicate region labels: ${labels.join(' | ')}`).toBe(
        labels.length
      );
    }
  );
});

describe.skipIf(!webBuilt)('built marketing output', () => {
  it('AC5: the hero has exactly one primary CTA', () => {
    const d = doc(homePage);
    expect(d.querySelectorAll('.hero .hero__cta--primary').length).toBe(1);
  });

  it('AC7: the footer renders labelled link columns', () => {
    const d = doc(homePage);
    const cols = d.querySelectorAll('footer .footer__col');
    expect(cols.length).toBeGreaterThanOrEqual(3);
    for (const col of cols) {
      expect(col.querySelector('h2')?.textContent?.trim()).toBeTruthy();
      expect(col.querySelectorAll('a').length).toBeGreaterThan(0);
    }
  });

  /**
   * spec/site-now-surface — the emitted public Now surface.
   *
   * Asserted against built HTML, not the projection object: the projection being
   * right proves the parser, not the page. Every check below would still pass
   * with a broken parser and fail with a broken template, which is the half the
   * Python suite cannot see.
   */
  it('now AC1: /now/ emits exactly one <h1> reading "Now"', () => {
    const d = doc(NOW_PAGE);
    const h1s = [...d.querySelectorAll('h1')].map((h) => h.textContent?.trim());
    expect(h1s).toEqual(['Now']);
  });

  it('now AC1: no /work/ page, redirect, or navigation target survives', () => {
    expect(existsSync(join(BUILD_ROOT, 'work', 'index.html'))).toBe(false);
    for (const page of walk(BUILD_ROOT, (n) => n === 'index.html')) {
      if (page.startsWith(DOCS_ROOT)) continue; // docs content quotes history
      const html = readFileSync(page, 'utf8');
      expect(html, `${relative(BUILD_ROOT, page)} still links /work/`).not.toMatch(
        /href="[^"]*\/work\/"/
      );
    }
  });

  it('now AC10: primary navigation offers Now at /now/ in place of Work', () => {
    const d = doc(homePage);
    const navHrefs = [...d.querySelectorAll('.nav__links a, .nav__drawer a')].map((a) => ({
      label: a.textContent?.replace(/\s+/g, ' ').trim(),
      href: a.getAttribute('href'),
    }));
    const now = navHrefs.filter((l) => l.href?.endsWith('/now/'));
    expect(now.length).toBeGreaterThanOrEqual(2); // desktop list + mobile drawer
    for (const link of now) expect(link.label).toBe('Now');
    expect(navHrefs.some((l) => l.href?.endsWith('/work/'))).toBe(false);
  });

  it('shared chrome AC3/AC4/AC7/AC8: marketing navigation and footer render the approved contract', () => {
    const expected = JSON.parse(readFileSync(SHARED_CHROME_PROJECTION, 'utf8'));
    const d = doc(homePage);
    const base = '/agent-ready-repo';
    const expectedHeader = expected.header.map((link: { label: string; target: string }) => ({
      label: link.label,
      href: `${base}${link.target}`,
    }));

    for (const selector of ['.nav__links', '.nav__drawer']) {
      const links = [...d.querySelectorAll<HTMLAnchorElement>(`${selector} a`)];
      expect(links.map((link) => ({
        label: link.textContent?.replace(/\s+/g, ' ').trim().replace(/ →$/, ''),
        href: link.getAttribute('href'),
      }))).toEqual(expectedHeader);
      expect(links.at(-1)?.classList.contains('nav__cta')).toBe(true);
      for (const [index, link] of links.entries()) {
        const expectedLink = expected.header[index];
        // The CTA carries a decorative `→`, so its accessible name is checked by
        // the label comparison above rather than by the shared contract.
        if (expectedLink.id === 'try-the-build-loop') {
          expect(link.getAttribute('target'), `${selector} CTA: same tab`).toBeNull();
          expect(link.hasAttribute('rel'), `${selector} CTA: no rel`).toBe(false);
          continue;
        }
        expectSharedChromeLinkContract(link, expectedLink, base, `${selector} ${expectedLink.id}`);
      }
    }

    const columns = [...d.querySelectorAll('footer .footer__col')];
    expect(columns.map((column) => column.querySelector('h2')?.textContent?.trim())).toEqual(
      expected.footer.map((column: { label: string }) => column.label)
    );
    for (const [index, column] of columns.entries()) {
      const expectedColumn = expected.footer[index];
      const links = [...column.querySelectorAll<HTMLAnchorElement>('a')];
      expect(links.map((link) => link.textContent?.replace(/\s+/g, ' ').trim().replace(/ external$/, '').replace(/ ↗$/, ''))).toEqual(
        expectedColumn.destinations.map((link: { label: string }) => link.label)
      );
      for (const [linkIndex, link] of links.entries()) {
        const expectedLink = expectedColumn.destinations[linkIndex];
        expect(link.getAttribute('href')).toBe(
          expectedLink.kind === 'internal' ? `${base}${expectedLink.target}` : expectedLink.target
        );
        expect(link.hasAttribute('rel')).toBe(false);
        expect(link.getAttribute('target')).toBeNull();
        const glyph = link.querySelector('[aria-hidden="true"]');
        if (expectedLink.kind === 'external') {
          // The glyph must be hidden from assistive technology and the accessible
          // name must read "<label> external" — not "<label> ↗ external".
          expect(glyph?.textContent?.trim()).toBe('↗');
          expect(link.querySelector('.visually-hidden')?.textContent?.trim()).toBe('external');
          const accessibleName = [...link.childNodes]
            .filter((node) => !(node as Element).getAttribute?.('aria-hidden'))
            .map((node) => node.textContent)
            .join('')
            .replace(/\s+/g, ' ')
            .trim();
          expect(accessibleName).toBe(`${expectedLink.label} external`);
        } else {
          expect(link.textContent?.includes('↗')).toBe(false);
          expect(glyph).toBeNull();
          expect(link.querySelector('.visually-hidden')).toBeNull();
        }
      }
    }
    expect(d.querySelector('.footer__brand')?.textContent?.trim()).toBe('agent-ready-repo');
    expect(d.querySelector('.footer__tag')?.textContent?.trim()).toBe(
      'The supervised AI operating model for software teams.'
    );
  });

  /**
   * spec/tech-site-polish-batch's sibling defect, found later: every one of the
   * 22 emitted /packs/* pages read "above.Browse the catalogue" or
   * "Desktop.Browse the catalogue", with no space between the sentence and the
   * link.
   *
   * Astro's `compressHTML` (on by default) strips the whitespace between a text
   * node and an element that opens on the next source line, so authored prose
   * reading `above.\n<a>Browse` emits `above.<a>Browse`. Both install branches
   * of `pages/packs/[pack].astro` carried it -- 7 pages through the no-plugin
   * branch, 15 through the plugin branch -- and the repair is the explicit
   * `{' '}` that `Hero.astro` already uses for the same reason.
   *
   * Asserted here because it is invisible everywhere else: nothing in the source
   * is wrong to look at, so no source-level lint can see it, and only the
   * emitted page shows the two words welded.
   *
   * Deliberately NARROW. An earlier version of this guard tried to state a
   * general rule -- no clause of prose welded to any following element, anywhere
   * on the page -- and it cost four review rounds without converging: a
   * document-wide `textContent` scan could not tell the defect from two adjacent
   * blocks; a punctuation class admitted the opposite error each time it was
   * corrected, first redding a valid `file.Name`, then a valid
   * `the "<code>pack</code>"`, then an ordinary `A fact.<sup>1</sup>` footnote;
   * and bounding it by element set still missed the element-preceded case. The
   * general rule needs a taxonomy of which elements and which punctuation may
   * abut, and that taxonomy has no natural edge.
   *
   * So this asserts the thing that was actually measured and actually broken:
   * the install note's catalogue link is preceded by whitespace. It checks every
   * emitted pack page, because each pack renders only one of the two install
   * branches and a sampled page would exercise half the template.
   */
  it('every pack page spaces the install note from its catalogue link', () => {
    const packDirs = readdirSync(join(BUILD_ROOT, 'packs'))
      .filter((name) => statSync(join(BUILD_ROOT, 'packs', name)).isDirectory());
    expect(packDirs.length).toBeGreaterThan(1);

    const welded: string[] = [];
    let checked = 0;

    for (const name of packDirs) {
      const notes = doc(join(BUILD_ROOT, 'packs', name, 'index.html'))
        .querySelectorAll('.install-note');
      // Each page carries the `agentbundle` note plus exactly one install-route
      // note, and only the latter links to the catalogue.
      const links = [...notes].flatMap((note) =>
        [...note.querySelectorAll('a[href$="/catalogue/"]')],
      );
      expect(links.length, `packs/${name} emitted no install-note catalogue link`).toBe(1);

      for (const link of links) {
        checked += 1;
        const before = link.previousSibling;
        const left = before?.textContent ?? '';
        if (!/\s$/.test(left)) {
          welded.push(`packs/${name}: "...${left.slice(-40)}" + <a>"${link.textContent}"`);
        }
      }
    }

    // Guards the guard: a selector that stopped matching would otherwise report
    // green having compared nothing.
    expect(checked, 'no install-note link was examined').toBe(packDirs.length);
    expect(welded, `install-note prose welded to its catalogue link:\n${welded.join('\n')}`)
      .toEqual([]);
  });

  it('shared chrome AC8: current states are route-specific and fragments stay non-current', () => {
    const readPage = (path: string) => doc(join(BUILD_ROOT, path, 'index.html'));
    const home = doc(homePage);
    expect(home.querySelectorAll('[href*="#"][aria-current]').length).toBe(0);
    expect(readPage('now').querySelectorAll('[href$="/now/"][aria-current="page"]').length).toBeGreaterThan(1);
    expect(readPage('catalogue').querySelectorAll('[href$="/catalogue/"][aria-current="page"]').length).toBeGreaterThan(1);
    // `/packs/` itself is a redirect stub with no chrome; the pack and journey
    // descendants that carry chrome are the ones the category-current rule owns.
    for (const descendant of ['packs/core', 'journeys', 'journeys/core']) {
      expect(readPage(descendant).querySelectorAll('[href$="/catalogue/"][aria-current="location"]').length)
        .toBeGreaterThan(1);
    }

    // AC8 applies the same semantics in footers. Scoped to `footer` because the
    // desktop nav and mobile drawer alone satisfy any whole-document count, so a
    // footer that dropped `aria-current` would pass every assertion above.
    const footerCurrent = (path: string, selector: string) =>
      readPage(path).querySelectorAll(`footer ${selector}`).length;
    expect(footerCurrent('now', '[href$="/now/"][aria-current="page"]')).toBe(1);
    expect(footerCurrent('catalogue', '[href$="/catalogue/"][aria-current="page"]')).toBe(1);
    expect(footerCurrent('packs/core', '[href$="/catalogue/"][aria-current="location"]')).toBe(1);
    expect(footerCurrent('journeys/core', '[href$="/catalogue/"][aria-current="location"]')).toBe(1);
    // Fragment destinations stay non-current in the footer too.
    expect(footerCurrent('now', '[href*="#"][aria-current]')).toBe(0);
  });

  it('shared chrome AC4–AC9: docs keeps native Starlight controls inside the Rail line shell', () => {
    if (!docsBuilt) throw new Error('docs emitted-output guard requires build/docs/');
    const expected = JSON.parse(readFileSync(DOCS_SHARED_CHROME_PROJECTION, 'utf8'));
    const base = '/agent-ready-repo';
    const home = doc(DOCS_HOME);
    const nested = doc(join(DOCS_ROOT, 'guides/_shared/how-to/install-agentbundle/index.html'));
    const labels = (links: HTMLAnchorElement[]) => links.map((link) =>
      link.textContent?.replace(/\s+/g, ' ').trim().replace(/ ↗ external$/, '')
    );

    // spec/docs-site-rail-shell AC1: the product strip and phone Product
    // disclosure are gone; product destinations live in the footer.
    expect(home.querySelector('nav[aria-label="Product orientation"]')).toBeNull();
    expect(home.querySelector('nav[aria-label="Product navigation"]')).toBeNull();

    // Starlight 0.42 moved the mobile menu to the popover API: the trigger is a bare
    // `button[popovertarget]` and the pane is an `sl-sidebar-pane[popover]`, so the
    // old `starlight-menu-button` / `aria-controls` pair no longer exists. Assert the
    // WIRING, not just the button's presence — `popovertarget` is inert unless it
    // names an element that actually carries `popover`; a presence-only check
    // stays green while the menu cannot open.
    const menuTrigger = home.querySelectorAll<HTMLButtonElement>('button.sl-menu-button');
    expect(menuTrigger.length).toBe(1);
    const sidebarPane = home.querySelector('#starlight__sidebar');
    expect(menuTrigger[0].getAttribute('popovertarget')).toBe('starlight__sidebar');
    expect(sidebarPane?.hasAttribute('popover')).toBe(true);
    expect(home.querySelectorAll('.sl-skip-link').length).toBe(1);
    expect(home.body.querySelector('a, button, summary')?.classList.contains('sl-skip-link')).toBe(true);
    // AC9 names twelve controls and applies to home AND nested guide routes, so
    // assert every one of them on both. `a[href="#_top"]` renders three times
    // natively, so singularity is not asserted for it.
    for (const [routeName, page] of [['home', home], ['nested', nested]] as const) {
      const only = (selector: string, expectedCount = 1) =>
        expect(
          page.querySelectorAll(selector).length,
          `${routeName}: ${selector}`
        ).toBe(expectedCount);
      only('header.header .rail-header');   // one top bar (docs Header override)
      only('a.site-title');                 // title
      only('site-search');                  // search
      // The theme toggle renders in the top bar and again in the phone menu
      // footer (Starlight's MobileMenuFooter), so presence, not a count.
      expect(page.querySelectorAll('.rail-theme').length, `${routeName}: theme toggle`).toBeGreaterThan(0);
      only('button.sl-menu-button');        // Docs menu trigger (popover invoker)
      only('#starlight__sidebar');          // sidebar
      only('nav.sidebar');
      only('.sl-skip-link');                // skip link
      only('h1');                           // page title
      only('head > meta[name="description"]');
      only('starlight-toc');                // table of contents
      only('mobile-starlight-toc');
      only('.main-frame');                  // content layout
      only('footer');
      // The skip link stays the first focusable control on both routes.
      expect(
        page.body.querySelector('a, button, summary')?.classList.contains('sl-skip-link'),
        `${routeName}: skip link first`
      ).toBe(true);
    }
    // The docs site may override only these seams. Header, Sidebar, and
    // ThemeSelect are the Rail line shell (spec/docs-site-rail-shell); Search,
    // Pagination, and the page frame stay Starlight's.
    const docsConfig = readFileSync(join(REPO_ROOT, 'docs-site/astro.config.ts'), 'utf8');
    const componentsBlock = docsConfig.slice(
      docsConfig.indexOf('components: {'),
      docsConfig.indexOf('}', docsConfig.indexOf('components: {'))
    );
    const overrides = [...componentsBlock.matchAll(/(\w+):\s*'\.\//g)].map((m) => m[1]);
    expect(overrides.length, 'docs component overrides were not parsed').toBeGreaterThan(0);
    expect(new Set(overrides), 'docs may override only the approved Starlight seams').toEqual(
      new Set([
        'Footer', 'Header', 'PageTitle', 'Sidebar', 'ThemeSelect',
      ])
    );

    // Edit control and pagination are Starlight-owned and singular on the nested
    // guide route, which is where they render.
    expect(nested.querySelectorAll('a[href*="/edit/"]').length).toBe(1);
    expect(nested.querySelectorAll('.pagination-links').length).toBe(1);
    expect(nested.querySelectorAll('nav[aria-label="Breadcrumbs"], .docs-breadcrumbs').length)
      .toBeLessThanOrEqual(1);

    const footer = nested.querySelector('footer.docs-site-footer');
    expect(nested.querySelectorAll('footer').length).toBe(1);
    // Print suppression of these groups is NOT asserted here. This suite runs
    // under jsdom, which cannot resolve a cascade across linked stylesheets under
    // print media, so any assertion here passes on broken output. The real guard
    // is the browser case in `e2e/site-quality-gate.spec.ts`
    // (spec/docs-site-print-chrome-suppression AC1-AC3).
    expect([...footer!.querySelectorAll('.docs-site-footer__group h2')].map((heading) => heading.textContent?.trim()))
      .toEqual(expected.footer.map((group: { label: string }) => group.label));
    for (const [index, group] of [...footer!.querySelectorAll('.docs-site-footer__group')].entries()) {
      const expectedGroup = expected.footer[index];
      const links = [...group.querySelectorAll<HTMLAnchorElement>('a')];
      expect(labels(links)).toEqual(expectedGroup.destinations.map((link: { label: string }) => link.label));
      for (const [linkIndex, link] of links.entries()) {
        expectSharedChromeLinkContract(
          link, expectedGroup.destinations[linkIndex], base,
          `docs footer ${expectedGroup.destinations[linkIndex].id}`
        );
      }
    }
    // AC8 in the docs footer, stated exactly rather than as "something is current".
    // `/docs/` is the exact page on the docs home and a category ancestor on a
    // nested route, so the two routes must differ — a footer using `page`
    // everywhere, or carrying no current state at all, has to fail.
    for (const [routeName, page, expectedState] of [
      ['home', home, 'page'],
      ['nested', nested, 'location'],
    ] as const) {
      const routeFooter = page.querySelector('footer');
      const allDocs = [...routeFooter!.querySelectorAll<HTMLAnchorElement>('a[href$="/docs/"]')];
      expect(allDocs.length, `${routeName} footer: an All docs link`).toBeGreaterThan(0);
      for (const link of allDocs) {
        expect(
          link.getAttribute('aria-current'),
          `${routeName} footer: /docs/ current state`
        ).toBe(expectedState);
      }
      // No fragment destination claims current state, in either footer.
      for (const link of routeFooter!.querySelectorAll('[aria-current]')) {
        expect(
          link.getAttribute('href'),
          `${routeName} footer: fragments stay non-current`
        ).not.toContain('#');
      }
    }
    expect(footer?.textContent?.replace(/\s+/g, ' ').trim()).toContain(`© ${new Date().getFullYear()} · agent-ready-repo`);
    expect(footer?.textContent).not.toContain('The supervised AI operating model for software teams.');
    expect(footer?.textContent).not.toContain('Platform');
    // AC4 says the groups follow Starlight pagination. "Both present" is not that:
    // a reversed order would satisfy a presence check.
    const footerChildren = [...footer!.querySelectorAll('*')];
    const paginationIndex = footerChildren.findIndex((el) => el.classList.contains('pagination-links'));
    const firstGroupIndex = footerChildren.findIndex((el) =>
      el.classList.contains('docs-site-footer__group')
    );
    expect(paginationIndex, 'docs footer renders Starlight pagination').toBeGreaterThanOrEqual(0);
    expect(firstGroupIndex, 'docs footer renders the shared groups').toBeGreaterThanOrEqual(0);
    expect(paginationIndex, 'the shared groups must follow Starlight pagination')
      .toBeLessThan(firstGroupIndex);
  });

  it('now AC3–AC4: every release group names its package, version, date and changelog source', () => {
    const projection = JSON.parse(readFileSync(NOW_PROJECTION, 'utf8'));
    // /now/ became page 1 of a paginated index when the release count made one
    // page 120 viewport heights long. The criterion is unchanged — EVERY
    // release group must still name its package, version, date and source —
    // so the subject is now every index page rather than the single page this
    // originally read. Narrowing it to page 1 would have quietly dropped 136
    // of 156 releases out of the check.
    const pageDir = join(BUILD_ROOT, 'now', 'page');
    const indexPages = [
      NOW_PAGE,
      ...(existsSync(pageDir)
        ? readdirSync(pageDir, { withFileTypes: true })
            .filter((e) => e.isDirectory())
            // Directory enumeration is lexical on the CI filesystem, so page
            // 10 otherwise precedes page 2. The 181st release is the first one
            // that creates page 10 and exposed the mismatch.
            .sort((a, b) => Number(a.name) - Number(b.name))
            .map((e) => join(pageDir, e.name, 'index.html'))
            .filter((f) => existsSync(f))
        : []),
    ];
    const groups = indexPages.flatMap((page) => [...doc(page).querySelectorAll('.now-release')]);
    expect(groups.length).toBe(projection.groups.length);

    // Descending by release date within each page, which is the contract's
    // order. Checked per page: concatenating the pages and sorting the whole
    // run would also pass if two PAGES were emitted out of order, which the
    // ordering guard in the pagination suite covers by slug set instead.
    for (const page of indexPages) {
      const dates = [...doc(page).querySelectorAll('.now-release')]
        .map((g) => g.querySelector('time')?.getAttribute('datetime') ?? '');
      expect([...dates], `${relative(BUILD_ROOT, page)} is not in descending date order`)
        .toEqual([...dates].sort().reverse());
    }

    // Parsed ONCE, outside the loop. The emitted changelog is ~1 MB, so
    // re-parsing it per release group is O(groups x page) and timed this test
    // out at 5000ms in CI once the changelog reached 12 groups. The document is
    // only read below, so one parse is equivalent to one parse per iteration.
    const changelogPage = join(DOCS_ROOT, 'changelog', 'index.html');
    const emitted = existsSync(changelogPage)
      ? new JSDOM(readFileSync(changelogPage, 'utf8')).window.document
      : null;

    groups.forEach((group, i) => {
      const expected = projection.groups[i];
      expect(group.querySelector('time')?.getAttribute('datetime')).toBe(expected.date);
      const name = group.querySelector('.now-release__name')?.textContent ?? '';
      for (const pkg of expected.packages) {
        expect(name).toContain(pkg.name);
        expect(name).toContain(pkg.version);
      }
      const source = group.querySelector('.now-release__source')?.getAttribute('href') ?? '';
      expect(source).toContain('/docs/changelog/');
      expect(source.endsWith(`#${expected.changelogAnchor}`)).toBe(true);
      expect(group.querySelectorAll('.now-highlight').length).toBe(expected.highlights.length);

      // Resolve the fragment against the EMITTED changelog, not against the
      // projection that produced it. Comparing the page to its own input is
      // self-ratifying: a wrong anchor written into the projection would appear
      // on the page and match, and this assertion would agree with the mistake.
      // Verified by seeding `does-not-exist-anchor`, which passes the
      // projection-only comparison and fails this one.
      if (emitted) {
        expect(
          emitted.getElementById(expected.changelogAnchor),
          `Now links #${expected.changelogAnchor}, absent from the emitted changelog`
        ).not.toBeNull();
      }
    });
  });

  it('now AC4: each Now anchor resolves to its OWN changelog heading', () => {
    // Correspondence, not membership. `changelog.md` has two
    // `[core][2.3.0] — 2026-08-07` headings, so github-slugger emits one plain id
    // and one `-1`; if the generator assigned them in the opposite order both ids
    // would still exist on the page and a membership check would pass while every
    // source link pointed at the wrong release.
    //
    // Lives here rather than in the pytest module because this suite runs in
    // `pages.yml` AFTER both builds, whereas the pytest module runs in
    // `build-check.yml` with no site build and could only ever skip.
    const changelogPage = join(DOCS_ROOT, 'changelog', 'index.html');
    if (!existsSync(changelogPage)) {
      throw new Error(
        'built docs changelog missing — run the combined build before this suite'
      );
    }
    const emitted = new JSDOM(readFileSync(changelogPage, 'utf8')).window.document;
    const projection = JSON.parse(readFileSync(NOW_PROJECTION, 'utf8'));
    expect(projection.groups.length).toBeGreaterThan(0);

    const normalise = (value: string) => value.replace(/\s+/g, ' ').trim();
    for (const group of projection.groups) {
      const target = emitted.getElementById(group.changelogAnchor);
      expect(target, `#${group.changelogAnchor} is absent from the changelog`).not.toBeNull();
      // A release stored as a record renders its anchor as an empty inline
      // `<a id>` on its own line, which Markdown wraps in a `<p>` BEFORE the
      // heading, so the id names that anchor rather than the heading. Resolve
      // the heading it introduces: the target itself or its enclosing heading
      // when it is one, else the first h1-h6 at or after it (the next element
      // sibling of its block, or that sibling's first heading descendant,
      // since Starlight wraps headings in a div).
      const headingSelector = 'h1, h2, h3, h4, h5, h6';
      let heading: Element | null = target!.closest(headingSelector);
      if (heading === null) {
        const block =
          target!.parentElement?.tagName === 'P' ? target!.parentElement : target!;
        const next = block.nextElementSibling;
        heading = next === null ? null : next.matches(headingSelector)
          ? next
          : next.querySelector(headingSelector);
      }
      expect(
        heading,
        `#${group.changelogAnchor} is not a heading and no heading follows it`
      ).not.toBeNull();
      // Starlight appends an anchor-link affordance to headings, so compare the
      // heading's own text rather than requiring exact equality.
      expect(normalise(heading!.textContent ?? '')).toContain(normalise(group.heading));
    }
  });

  it('now AC4: repeated release headings get distinct anchors, original first', () => {
    // Grounded in the real file's two genuine repeats rather than derived from a
    // pattern: `/-\d+$/` matches every date-suffixed anchor (`…--2026-08-17`
    // ends in `-17`), so a shape-based duplicate detector tests nothing. These
    // two bases are where the parser's `-N` counter and github-slugger must agree.
    const changelogPage = join(DOCS_ROOT, 'changelog', 'index.html');
    if (!existsSync(changelogPage)) {
      throw new Error('built docs changelog missing — run the combined build first');
    }
    const html = readFileSync(changelogPage, 'utf8');
    const ids = [...html.matchAll(/<h[1-6][^>]*\bid="([^"]+)"/g)].map((m) => m[1]);
    for (const base of ['core255--2026-08-10', 'core230--2026-08-07']) {
      expect(ids, `${base} should still be a repeated heading`).toContain(base);
      expect(ids).toContain(`${base}-1`);
      expect(ids.indexOf(base)).toBeLessThan(ids.indexOf(`${base}-1`));
    }
  });

  it('now AC9: emitted Now text carries no Unreleased or development-state vocabulary', () => {
    const d = doc(NOW_PAGE);
    const text = (d.querySelector('main')?.textContent ?? '').toLowerCase();
    expect(text.length).toBeGreaterThan(0);
    for (const forbidden of ['unreleased', 'work index', 'backlog', 'queue', 'in progress']) {
      expect(text, `Now leaks ${forbidden}`).not.toContain(forbidden);
    }
    // Markdown emphasis is rendered, never printed: a literal ** on a public
    // page is the symptom of handing the template raw Markdown.
    expect(text).not.toContain('**');
  });

  // now AC8 (empty state) is covered by src/test/NowHighlights.test.ts, which
  // RENDERS the zero-group branch through the container. It cannot be asserted
  // from `build/` because the live projection is non-empty, and the earlier
  // template-grep form here could not catch a broken link.

  it('now AC7: the built page is a pure function of the committed projection', () => {
    // No clock, no window, no build date reaches the page. A date-derived filter
    // would make the same source emit different HTML tomorrow.
    // Both files: the page holds the projection import and the schema guard, the
    // component holds the date formatting. Scanning only the page left the
    // formatter — the one place a clock could enter — unscanned after extraction.
    //
    // Comments are stripped first. Both files explain in prose WHY they avoid
    // `new Date(iso)`, and a raw text scan matches that explanation, so the guard
    // fired on the very comment documenting the correct behaviour.
    const stripComments = (src: string) =>
      src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:])\/\/.*$/gm, '$1');
    for (const rel of [
      'web/src/pages/now/index.astro',
      'web/src/components/now/NowHighlights.astro',
    ]) {
      const code = stripComments(readFileSync(join(REPO_ROOT, rel), 'utf8'));
      expect(code, `${rel} reaches for a clock`).not.toMatch(/Date\.now|new Date\(/);
    }
    const projection = JSON.parse(readFileSync(NOW_PROJECTION, 'utf8'));
    expect(projection).not.toHaveProperty('launchDate');
  });
});

describe.skipIf(!docsBuilt)('typed guide asides in built output', () => {
  it('maps uppercase source names to Astro\'s lowercase emitted route', () => {
    expect(relative(DOCS_ROOT, builtGuidePage('guides/AGENTS.md'))).toBe(
      join('guides', 'agents', 'index.html')
    );
  });

  it('emits each source aside type as its own semantic container', () => {
    const failures: string[] = [];
    for (const source of walk(GUIDES_SRC, (name) => name.endsWith('.md'))) {
      const sourcePath = relative(REPO_ROOT, source);
      const page = builtGuidePage(sourcePath);
      if (!existsSync(page)) {
        failures.push(`${sourcePath}: missing ${relative(DOCS_ROOT, page)}`);
        continue;
      }
      const main = mainFragment(page);
      const expected = sourceCallouts(sourcePath).asides;
      for (const type of ASIDE_TYPES) {
        const built = main.querySelectorAll(`aside.starlight-aside--${type}`).length;
        if (built !== expected[type]) {
          failures.push(
            `${sourcePath}: ${built} built ${type} asides for ${expected[type]} in source`
          );
        }
      }
    }
    expect(failures, `classification/rendering drift:\n${failures.join('\n')}`).toEqual([]);
  }, SCAN_TIMEOUT_MS);

  it('keeps guide blockquotes tracked and every source aside structurally complete', () => {
    const failures: string[] = [];
    const allowedTypes = new Set<string>(ASIDE_TYPES);
    for (const source of walk(GUIDES_SRC, (name) => name.endsWith('.md'))) {
      const sourcePath = relative(REPO_ROOT, source);
      const page = builtGuidePage(sourcePath);
      if (!existsSync(page)) {
        failures.push(`${sourcePath}: missing built page`);
        continue;
      }
      const main = mainFragment(page);
      const expected = sourceCallouts(sourcePath);
      const blockquotes = [...main.querySelectorAll('blockquote')].filter(
        (element) => !element.closest('aside.starlight-aside')
      );
      if (blockquotes.length !== expected.blockquotes) {
        failures.push(
          `${sourcePath}: ${blockquotes.length} built blockquotes for ${expected.blockquotes} in source`
        );
      }

      const expectedAsides = ASIDE_TYPES.reduce((sum, type) => sum + expected.asides[type], 0);
      const asides = [...main.querySelectorAll('aside.starlight-aside')];
      if (asides.length !== expectedAsides) {
        failures.push(
          `${sourcePath}: ${asides.length} built asides for ${expectedAsides} source asides`
        );
      }
      for (const aside of asides) {
        const types = [...aside.classList]
          .filter((name) => name.startsWith('starlight-aside--'))
          .map((name) => name.replace('starlight-aside--', ''));
        if (types.length !== 1 || !allowedTypes.has(types[0])) {
          failures.push(`${sourcePath}: aside has invalid type classes ${types.join(',')}`);
        }
        if (!normalizedText(aside.querySelector('.starlight-aside__title')?.textContent)) {
          failures.push(`${sourcePath}: aside is missing a visible title`);
        }
        if (aside.querySelectorAll('.starlight-aside__icon').length !== 1) {
          failures.push(`${sourcePath}: aside does not have exactly one icon`);
        }
      }
    }
    expect(failures, `whole-guide aside drift:\n${failures.join('\n')}`).toEqual([]);
  }, SCAN_TIMEOUT_MS);
});

/**
 * spec/install-to-ship-walkthrough — AC1-AC11, AC13, AC14.
 *
 * These read emitted HTML rather than `guides/README.md`. A source-altitude
 * copy was cut deliberately: `_check_site_route` in the Python entry-link suite
 * returns without validating a fragment on a docs route, and a walkthrough
 * authored inside an HTML comment satisfies a raw-source heading scan while
 * rendering nothing. AC12 (route preservation) is a set difference against
 * notes/route-baseline.txt and runs as a step in T5, not here.
 */
describe.skipIf(!docsBuilt || !webBuilt)('install-to-ship walkthrough', () => {
  const WALKTHROUGH_ID = 'the-install-to-ship-walkthrough';
  const HUB = join(DOCS_ROOT, 'guides/index.html');
  const HUB_HREF = `${DOCS_BASE_PATH}guides/#${WALKTHROUGH_ID}`;

  /** Stage names in contract order (AC2). Matched case-insensitively against headings. */
  const STAGES = [
    'adopt the catalogue',
    'shape what to build',
    'build it',
    'decide together',
    'ship and report',
  ] as const;

  /** AC3's closed set. Written here from the spec, never read off the page. */
  const ACTIVITIES = [
    'installation',
    'shaping',
    'architecture',
    'core intake',
    'build',
    'governance',
    'release',
    'reporting',
  ] as const;

  const hub = () => doc(HUB);
  const text = (n: Element | null | undefined) => (n?.textContent ?? '').replace(/\s+/g, ' ').trim();

  /**
   * Heading level of an emitted node, or 0.
   *
   * Starlight wraps every heading in `<div class="sl-heading-wrapper level-hN">`
   * alongside its anchor-link, so section content are siblings of the WRAPPER,
   * not of the heading. Walking the heading's own siblings finds only the
   * anchor icon and returns an empty section.
   */
  function headingLevel(el: Element): number {
    const wrapped = [...el.classList].find((c) => /^level-h[1-6]$/.test(c));
    if (wrapped) return Number(wrapped.slice(-1));
    return /^H[1-6]$/.test(el.tagName) ? Number(el.tagName.slice(1)) : 0;
  }

  function headingEl(el: Element): Element {
    return el.querySelector('h1,h2,h3,h4,h5,h6') ?? el;
  }

  /**
   * Elements of the level-2 section whose heading matches `match`.
   *
   * Scoping matters: Starlight renders a full sidebar of guide links on EVERY
   * page, so a document-wide href scan is satisfied by navigation chrome and
   * cannot fail. A mutation deleting a step link from the branch section was
   * caught only after scoping to the section itself.
   */
  function sectionNodes(match: RegExp): Element[] {
    const d = hub();
    const wrappers = [...d.querySelectorAll('.sl-heading-wrapper.level-h2, h2')];
    const start = wrappers.find((w) => match.test(text(headingEl(w))));
    expect(start, `no level-2 section matching ${match}`).toBeTruthy();
    const from = start!.closest('.sl-heading-wrapper') ?? start!;
    const out: Element[] = [];
    for (let n = from.nextElementSibling; n && headingLevel(n) !== 2; n = n.nextElementSibling) {
      out.push(n);
    }
    return out;
  }

  /** Elements from the walkthrough heading up to the next level-2 heading. */
  function walkthroughNodes(): Element[] {
    const d = hub();
    const anchor = d.getElementById(WALKTHROUGH_ID);
    expect(anchor, `no element with id="${WALKTHROUGH_ID}" on the guide hub`).toBeTruthy();
    const start = anchor!.closest('.sl-heading-wrapper') ?? anchor!;
    const out: Element[] = [];
    for (let n = start.nextElementSibling; n && headingLevel(n) !== 2; n = n.nextElementSibling) {
      out.push(n);
    }
    return out;
  }

  /** Per-stage blocks: each level-3 heading and everything up to the next one. */
  /**
   * A *stage* is a heading labelled `P<n>` with a bare number, per the spec's
   * 2026-09-11 amendment. A heading labelled `P<n>b` is an alternative route —
   * it sits inside this section deliberately, so a reader sees it at the moment
   * they choose, but it is not a stage and takes no part in the count, the
   * prerequisite chain, the first-value set, or the successor chain.
   *
   * This was previously "every h3 in the section", which made any alternative
   * fail AC2. The guard still catches a sixth *numbered* stage, which is the
   * case it exists for.
   */
  const STAGE_LABEL = /^p\d+\s*·/i;

  function stageBlocks(): { heading: Element; body: Element[] }[] {
    const blocks: { heading: Element; body: Element[] }[] = [];
    let inStage = false;
    for (const n of walkthroughNodes()) {
      if (headingLevel(n) === 3) {
        inStage = STAGE_LABEL.test(text(headingEl(n)).trim());
        if (inStage) blocks.push({ heading: headingEl(n), body: [] });
      } else if (inStage && blocks.length) {
        blocks[blocks.length - 1].body.push(n);
      }
    }
    return blocks;
  }

  /** The one labelled line in a stage body, e.g. "Prerequisite:" or "First value:". */
  function labelled(body: Element[], label: string): string | undefined {
    for (const el of body) {
      const t = text(el);
      const i = t.toLowerCase().indexOf(`${label.toLowerCase()}:`);
      if (i !== -1) return t.slice(i + label.length + 1).trim();
    }
    return undefined;
  }

  it('AC1 — the guide hub names the walkthrough', () => {
    const el = hub().getElementById(WALKTHROUGH_ID);
    expect(el, `no id="${WALKTHROUGH_ID}"`).toBeTruthy();
    expect(text(el!).toLowerCase()).toContain('the install-to-ship walkthrough');
  });

  it('AC2 — five stages in contract order', () => {
    const headings = stageBlocks().map((b) => text(b.heading).toLowerCase());
    expect(headings, `stage headings: ${headings.join(' | ')}`).toHaveLength(STAGES.length);
    STAGES.forEach((name, i) => {
      expect(headings[i], `stage ${i + 1} should name "${name}"`).toContain(name);
    });
  });

  it('AC3 — the walkthrough names all eight lifecycle activities', () => {
    const body = walkthroughNodes().map((n) => text(n)).join(' ').toLowerCase();
    const missing = ACTIVITIES.filter((a) => !body.includes(a));
    expect(missing, `activities never named in the walkthrough: ${missing.join(', ')}`).toEqual([]);
  });

  it('AC4 — every prerequisite is none or an earlier stage', () => {
    const failures: string[] = [];
    stageBlocks().forEach((block, i) => {
      const raw = labelled(block.body, 'Prerequisite');
      if (!raw) {
        failures.push(`stage ${i + 1} states no prerequisite`);
        return;
      }
      const head = raw.split(/\*\*|For:/)[0];
      if (/\bnone\b/i.test(head)) return;
      const refs = [...head.matchAll(/\bP(\d)\b/g)].map((m) => Number(m[1]));
      if (refs.length === 0) {
        failures.push(`stage ${i + 1} prerequisite names neither "none" nor a stage: ${head.trim()}`);
        return;
      }
      for (const r of refs) {
        if (r > i) failures.push(`stage ${i + 1} depends on P${r}, which is not earlier`);
      }
    });
    expect(failures, failures.join('\n')).toEqual([]);
  });

  it('AC5 — five present, pairwise-distinct first values', () => {
    const values = stageBlocks().map((b) => labelled(b.body, 'First value'));
    values.forEach((v, i) => {
      expect(v, `stage ${i + 1} states no first value`).toBeTruthy();
      expect(v!.length, `stage ${i + 1} first value is empty`).toBeGreaterThan(0);
    });
    const normalized = values.map((v) => (v ?? '').toLowerCase());
    expect(new Set(normalized).size, `first values are not distinct: ${normalized.join(' | ')}`)
      .toBe(values.length);
  });

  it('AC6 — every stage but the last links to its successor', () => {
    const blocks = stageBlocks();
    const ids = blocks.map((b) => b.heading.getAttribute('id'));
    const failures: string[] = [];
    for (let i = 0; i < blocks.length - 1; i++) {
      const nextId = ids[i + 1];
      const nextName = STAGES[i + 1];
      const anchors = blocks[i].body.flatMap((el) => [...el.querySelectorAll('a')]);
      // One anchor must carry BOTH the naming text and the target: two separate
      // anchors, one right and one wrong, is the failure this guards.
      const bound = anchors.some(
        (a) =>
          a.getAttribute('href') === `#${nextId}` &&
          text(a).toLowerCase().includes(nextName),
      );
      if (!bound) {
        failures.push(
          `stage ${i + 1} has no single anchor naming "${nextName}" and targeting #${nextId}; ` +
            `anchors found: ${anchors.map((a) => `${text(a)}->${a.getAttribute('href')}`).join(', ') || 'none'}`,
        );
      }
    }
    expect(failures, failures.join('\n')).toEqual([]);
  });

  it('AC7 — the catalogue-extension path sits outside the walkthrough', () => {
    const inside = walkthroughNodes().map((n) => text(n)).join(' ').toLowerCase();
    expect(inside, 'the catalogue-extension path is still inside the walkthrough')
      .not.toContain('extend the catalogue');
    expect(sectionNodes(/extend the catalogue/i).length, 'the branch section is empty')
      .toBeGreaterThan(0);
  });

  it('AC14 — the catalogue-extension branch keeps its four guides', () => {
    const required = [
      'catalogue-curation/explanation/why-catalogue-curation',
      'catalogue-curation/tutorials/your-first-skill',
      '_shared/how-to/build-an-org-stack-pack',
      '_shared/how-to/create-a-catalogue',
    ];
    const hrefs = sectionNodes(/extend the catalogue/i)
      .flatMap((n) => [...n.querySelectorAll('a')])
      .map((a) => a.getAttribute('href') ?? '');
    const missing = required.filter((slug) => !hrefs.some((h) => h.includes(slug)));
    expect(missing, `catalogue-extension branch lost links to: ${missing.join(', ')}`).toEqual([]);
  });

  /** AC8-AC10: one anchor per entry surface binding naming text AND target. */
  const ENTRIES: [string, string, () => string][] = [
    ['AC8', 'marketing landing page', () => homePage],
    ['AC9', 'documentation home', () => join(DOCS_ROOT, 'index.html')],
    ['AC10', 'getting-started page', () => join(DOCS_ROOT, 'getting-started/index.html')],
  ];

  for (const [ac, label, pathOf] of ENTRIES) {
    it(`${ac} — the ${label} enters the walkthrough`, () => {
      const page = pathOf();
      expect(existsSync(page), `${page} was not emitted`).toBe(true);
      const anchors = [...doc(page).querySelectorAll('a')];
      const bound = anchors.filter(
        (a) =>
          (a.getAttribute('href') ?? '').endsWith(HUB_HREF) &&
          text(a).toLowerCase().includes('install-to-ship walkthrough'),
      );
      expect(
        bound.length,
        `${label}: no anchor whose text names the install-to-ship walkthrough AND whose href ` +
          `ends with ${HUB_HREF}. Candidate hrefs: ` +
          anchors
            .map((a) => a.getAttribute('href') ?? '')
            .filter((h) => h.includes('guides/'))
            .join(', '),
      ).toBeGreaterThan(0);
    });
  }

  it('AC11 — the walkthrough heading is addressable in the built site', () => {
    expect(existsSync(HUB), `${HUB} was not emitted`).toBe(true);
    expect(
      readFileSync(HUB, 'utf8').includes(`id="${WALKTHROUGH_ID}"`),
      `the built guide hub carries no id="${WALKTHROUGH_ID}"`,
    ).toBe(true);
  });

  it('AC13 — internal links on the three entry surfaces resolve', () => {
    const surfaces = [homePage, join(DOCS_ROOT, 'index.html'), HUB];
    const failures: string[] = [];
    for (const page of surfaces) {
      for (const a of doc(page).querySelectorAll('a')) {
        const href = a.getAttribute('href') ?? '';
        if (!href.startsWith('/') || href.startsWith('//')) continue;
        const pathname = href.split('#')[0].split('?')[0];
        if (!pathname || /\.[a-z0-9]+$/i.test(pathname)) continue;
        const rel = pathname.replace(/^\/agent-ready-repo/, '').replace(/\/$/, '');
        const target = join(BUILD_ROOT, rel, 'index.html');
        if (!existsSync(target)) {
          failures.push(`${relative(BUILD_ROOT, page)}: ${href} -> no emitted ${relative(BUILD_ROOT, target)}`);
        }
      }
    }
    expect(failures, `unresolved internal links:\n${failures.join('\n')}`).toEqual([]);
  }, SCAN_TIMEOUT_MS);
});

/**
 * spec/desk-research-build-handover — AC1, AC2, AC3.
 *
 * AC2 reads authored Markdown and is deliberately OUTSIDE the build-gated
 * describe below: a source check that silently skips when the site has not been
 * built would be a control that cannot fail.
 */
/**
 * The whole-site scans have a memory budget, and until now it lived only in a
 * comment. That comment said "~217 built pages"; the tree reached 272 and a CI
 * worker died with SIGABRT on Node's default heap, while the same run passed
 * locally — so nothing announced the drift for 55 pages.
 *
 * This is the tripwire that comment needed. It is not a precise limit: the
 * ceiling is set below where the 7GB heap the CI step grants
 * (NODE_OPTIONS in .github/workflows/pages.yml) is expected to fail, so
 * growth trips a named assertion first rather than an out-of-memory abort
 * nobody can read.
 *
 * When it fires, raising both numbers is the cheap answer once. The better one
 * is sharding these scans across workers, because every raise buys less than
 * the last.
 */
const DOCS_PAGE_BUDGET = 360;

describe('whole-site scan budget', () => {
  it('stays under the page count the configured worker heap was sized for', () => {
    if (!docsBuilt) return expect(docsPages.length).toBe(0);
    expect(
      docsPages.length,
      `${docsPages.length} docs pages exceeds the ${DOCS_PAGE_BUDGET}-page budget these ` +
        'scans were sized for. Raise DOCS_PAGE_BUDGET and the ' +
        '--max-old-space-size in web/vitest.config.ts together, or shard the ' +
        'whole-site scans — do not raise one without the other.'
    ).toBeLessThanOrEqual(DOCS_PAGE_BUDGET);
  });
});

/**
 * catalogue-spec-site AC 10: every member contract of the catalogue
 * specification manifest has a rendered page and a served raw file, and each
 * raw JSON file's `$id` is its served draft URL. Member names come from the
 * canonical manifest loader, not from generator output.
 */
describe.skipIf(!docsBuilt)('catalogue specification draft output', () => {
  const DRAFT_URL = 'https://eugenelim.github.io/agent-ready-repo/docs/spec/catalogue/draft/';
  const draftRoot = join(DOCS_ROOT, 'spec/catalogue/draft');
  const script = [
    'import importlib.util, json, sys',
    'from pathlib import Path',
    'root = Path(sys.argv[1])',
    'spec = importlib.util.spec_from_file_location("sci", root / "tools/catalogue/sync_contract_inventory.py")',
    'mod = importlib.util.module_from_spec(spec)',
    'sys.modules["sci"] = mod',
    'spec.loader.exec_module(mod)',
    'rows = mod.load_manifest(root / "contracts")',
    'print(json.dumps([r.path for r in rows if r.role == "member"]))',
  ].join('\n');
  const members: string[] = (
    JSON.parse(execFileSync('python3', ['-c', script, REPO_ROOT], { encoding: 'utf8' })) as string[]
  ).map((path) => basename(path));

  it('lists at least one member', () => {
    expect(members.length).toBeGreaterThan(0);
  });

  it('renders a page and serves a raw file per member, with a draft $id', () => {
    for (const fileName of members) {
      const pageName = fileName.replace(/\./g, '-');
      expect(existsSync(join(draftRoot, pageName, 'index.html')), `${pageName} page`).toBe(true);
      const raw = join(draftRoot, fileName);
      expect(existsSync(raw), `${fileName} raw file`).toBe(true);
      if (fileName.endsWith('.json')) {
        const parsed = JSON.parse(readFileSync(raw, 'utf8')) as { $id?: string };
        expect(parsed.$id, `${fileName} $id`).toBe(`${DRAFT_URL}${fileName}`);
      }
    }
  });
});

describe('desk-research pack link integrity', () => {
  const PACK = join(REPO_ROOT, 'guides/desk-research');

  /** Every *.md under the pack, found by walking — never a literal list. */
  function packMarkdown(dir = PACK, out: string[] = []): string[] {
    for (const entry of readdirSync(dir)) {
      const p = join(dir, entry);
      if (statSync(p).isDirectory()) packMarkdown(p, out);
      else if (entry.endsWith('.md')) out.push(p);
    }
    return out;
  }

  it('AC2 — every inline in-tree link resolves', () => {
    const files = packMarkdown();
    // Traversal guard: the walk must find more than the pack root's own README,
    // or a verifier that never recursed would look identical to one that did.
    expect(files.length, 'the pack walk found no Markdown files').toBeGreaterThan(1);

    const failures: string[] = [];
    for (const file of files) {
      // Strip fenced and indented code first: link-shaped text in a sample is
      // not a published link, and reporting it would be a false defect.
      const src = readFileSync(file, 'utf8')
        .replace(/^```[\s\S]*?^```/gm, '')
        .replace(/^(?: {4}|\t).*$/gm, '');
      for (const m of src.matchAll(/(?<!!)\[[^\]]*\]\(([^)\s]+)\)/g)) {
        const raw = m[1];
        if (/^[a-z][a-z0-9+.-]*:/i.test(raw) || raw.startsWith('//') || raw.startsWith('#')) continue;
        const target = raw.split('#')[0];
        if (!target) continue;
        const resolved = join(file, '..', target);
        const ok =
          existsSync(resolved) &&
          (!statSync(resolved).isDirectory() || existsSync(join(resolved, 'README.md')));
        if (!ok) {
          failures.push(`${relative(REPO_ROOT, file)}: ${raw}`);
        }
      }
    }
    expect(failures, `unresolvable in-tree links:\n${failures.join('\n')}`).toEqual([]);
  });
});

describe.skipIf(!docsBuilt)('desk-research build handover', () => {
  const PACK_PAGE = join(DOCS_ROOT, 'guides/desk-research/index.html');
  const HANDOVER = 'guides/product-engineering/how-to/hand-an-intent-to-build';

  /** The one container Starlight puts a page's own authored Markdown in. */
  function articleBody(path: string): Element {
    const d = doc(path);
    const bodies = d.querySelectorAll('.sl-markdown-content');
    // Exactly one, asserted: a Starlight rename would otherwise yield zero and
    // every search inside it would pass vacuously.
    expect(
      bodies.length,
      `expected exactly one .sl-markdown-content on ${relative(DOCS_ROOT, path)}; ` +
        'a different count means Starlight renamed the container and this check ' +
        'is no longer scoped to the article body',
    ).toBe(1);
    return bodies[0];
  }

  function handoverAnchors(): HTMLAnchorElement[] {
    const body = articleBody(PACK_PAGE);
    return [...body.querySelectorAll('a')].filter((a) => {
      const href = a.getAttribute('href') ?? '';
      const text = (a.textContent ?? '').toLowerCase();
      return (
        href.includes(HANDOVER) &&
        text.includes('hand an intent') &&
        // A closed disclosure is in the body and binds text+target, but the
        // reader must open it first — that is not one click from the front door.
        a.closest('details') === null
      );
    }) as HTMLAnchorElement[];
  }

  it('AC1 — the pack front door links to the handover, in the article body', () => {
    expect(existsSync(PACK_PAGE), `${PACK_PAGE} was not emitted`).toBe(true);
    const anchors = handoverAnchors();
    expect(
      anchors.length,
      'no anchor in the desk-research article body binds handover naming text to the ' +
        'handover target outside a collapsed disclosure. Body anchors: ' +
        [...articleBody(PACK_PAGE).querySelectorAll('a')]
          .map((a) => `${(a.textContent ?? '').trim()}->${a.getAttribute('href')}`)
          .join(', '),
    ).toBeGreaterThan(0);
  });

  it('AC3 — the handover link resolves to an emitted page', () => {
    const anchors = handoverAnchors();
    expect(anchors.length, 'AC1 must hold before AC3 can be judged').toBeGreaterThan(0);
    for (const a of anchors) {
      const href = a.getAttribute('href') ?? '';
      const pathname = href.split('#')[0].split('?')[0].replace(/\/$/, '');
      const rel = pathname.replace(/^\/agent-ready-repo/, '');
      const target = join(BUILD_ROOT, rel, 'index.html');
      expect(existsSync(target), `${href} -> no emitted ${relative(BUILD_ROOT, target)}`).toBe(true);
    }
  });
});

/**
 * The Atom feed for `/now/`.
 *
 * The feed is the mechanism that lets `/now/` stop being the exhaustive
 * machine-readable record of everything shipped — see
 * docs/product/research/release-feed-length-survey.md. It is hand-built rather
 * than produced by `@astrojs/rss`, so the escaping and the Atom shape are ours
 * to get right and these assert them against a real XML parser rather than a
 * regex over the text.
 */
describe('/now/ Atom feed', () => {
  const FEED = join(BUILD_ROOT, 'now', 'feed.xml');
  const ATOM = 'http://www.w3.org/2005/Atom';

  const feedDoc = () => {
    if (!existsSync(FEED)) {
      throw new Error('build/now/feed.xml missing — run the web build before this suite');
    }
    // `text/xml`, not the default HTML parse: an HTML parser is forgiving and
    // would accept the malformed output this guard exists to catch.
    return new JSDOM(readFileSync(FEED, 'utf8'), { contentType: 'text/xml' }).window.document;
  };

  it('parses as XML and is an Atom feed', () => {
    const d = feedDoc();
    // jsdom reports a parse failure as a <parsererror> element rather than by
    // throwing, so asserting on the root tag alone would pass on broken XML.
    expect(d.querySelector('parsererror'), 'feed.xml is not well-formed XML').toBeNull();
    expect(d.documentElement.namespaceURI).toBe(ATOM);
    expect(d.documentElement.localName).toBe('feed');
  });

  it('carries one entry per released group, with unique permanent ids', () => {
    const d = feedDoc();
    const projection = JSON.parse(readFileSync(NOW_PROJECTION, 'utf8'));
    const entries = [...d.getElementsByTagNameNS(ATOM, 'entry')];
    expect(entries.length).toBe(projection.groups.length);

    const ids = entries.map((e) => e.getElementsByTagNameNS(ATOM, 'id')[0]?.textContent);
    expect(new Set(ids).size, 'entry ids must be unique').toBe(ids.length);
    for (const id of ids) {
      // A permalink, not an in-page anchor — see the resolvability guard below
      // for why the identity moved.
      expect(id).toMatch(/^https:\/\/[^\s#]+\/now\/[^/#]+\/$/);
    }
  });

  it('every entry id resolves to an emitted permalink page', () => {
    // An Atom `<id>` must be PERMANENT. These pointed at `/now/#<anchor>`
    // until the permalink route existed, which is only permanent while /now/
    // shows every release — paginating the index would have moved older
    // releases off that URL and silently broken every id naming one. This is
    // the guard that fails if the permalinks ever stop being emitted while the
    // feed keeps publishing their URLs.
    const d = feedDoc();
    const entries = [...d.getElementsByTagNameNS(ATOM, 'entry')];
    expect(entries.length).toBeGreaterThan(0);
    for (const e of entries) {
      const id = e.getElementsByTagNameNS(ATOM, 'id')[0]!.textContent!;
      expect(id, 'a feed id must be a permalink, not an in-page anchor').not.toContain('#');
      const slug = id.replace(/\/$/, '').split('/now/')[1];
      expect(
        existsSync(join(BUILD_ROOT, 'now', slug, 'index.html')),
        `feed entry ${id} has no emitted page`
      ).toBe(true);
    }
  });

  it('the index links every release to its own page', () => {
    // Two surfaces, one identity: what the feed calls a release and what /now/
    // links to must be the same URL, or a reader following either lands
    // somewhere the other does not know about.
    const d = feedDoc();
    const feedIds = new Set(
      [...d.getElementsByTagNameNS(ATOM, 'entry')].map(
        (e) => e.getElementsByTagNameNS(ATOM, 'id')[0]!.textContent!.replace(/\/$/, '').split('/now/')[1]
      )
    );
    // Across EVERY index page, not just page 1 — the index is paginated, and
    // reading only the first page would compare 156 feed entries against 20
    // links and fail for the wrong reason.
    const pageDir = join(BUILD_ROOT, 'now', 'page');
    const allIndexPages = [
      NOW_PAGE,
      ...(existsSync(pageDir)
        ? readdirSync(pageDir, { withFileTypes: true })
            .filter((e) => e.isDirectory())
            .map((e) => join(pageDir, e.name, 'index.html'))
            .filter((f) => existsSync(f))
        : []),
    ];
    const linked = new Set(
      allIndexPages.flatMap((p) =>
        [...doc(p).querySelectorAll('.now-release__link')].map(
          (a) => (a.getAttribute('href') ?? '').replace(/\/$/, '').split('/now/')[1]
        )
      )
    );
    expect(linked.size).toBe(feedIds.size);
    for (const slug of feedIds) {
      expect(linked.has(slug), `${slug} is in the feed but not linked from /now/`).toBe(true);
    }
  });

  it('dates are the RFC 3339 instants Atom requires, not bare dates', () => {
    const d = feedDoc();
    const stamps = [...d.getElementsByTagNameNS(ATOM, 'updated')].map((n) => n.textContent ?? '');
    expect(stamps.length).toBeGreaterThan(0);
    for (const stamp of stamps) {
      expect(stamp).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
    }
  });

  it('markup inside a highlight survives as escaped content, not as raw XML', () => {
    // The real corpus contains `agentbundle upgrade --skill <name>`. Unescaped,
    // that `<` opens a bogus element and the whole feed stops parsing — so this
    // asserts the round trip on real data rather than on a fixture.
    const d = feedDoc();
    const contents = [...d.getElementsByTagNameNS(ATOM, 'content')].map((n) => n.textContent ?? '');
    expect(contents.some((c) => c.includes('<code>')), 'no entry carried a code span').toBe(true);
    expect(contents.some((c) => c.includes('<strong>')), 'no entry carried emphasis').toBe(true);
  });

  it('/now/ advertises the feed, and the advertised file exists', () => {
    const link = doc(NOW_PAGE).querySelector('link[rel="alternate"][type="application/atom+xml"]');
    expect(link, '/now/ must advertise its feed or no reader can discover it').not.toBeNull();
    const href = link!.getAttribute('href') ?? '';
    const rel = href.replace(/^\/agent-ready-repo/, '');
    expect(existsSync(join(BUILD_ROOT, rel)), `${href} -> no emitted file`).toBe(true);
  });
});

describe('the feed escaper', () => {
  it('escapes every XML metacharacter, ampersand first', async () => {
    // `&` is the branch the real corpus never reaches — no highlight contains
    // one today — so it is only ever exercised here. Ampersand must be replaced
    // BEFORE the others or `<` becomes `&amp;lt;`; the combined input below is
    // what catches that ordering, which a per-character test would not.
    const { xmlEscape } = await import('../pages/now/feed.xml');
    expect(xmlEscape('&')).toBe('&amp;');
    expect(xmlEscape('<name>')).toBe('&lt;name&gt;');
    expect(xmlEscape(`"quoted" 'single'`)).toBe('&quot;quoted&quot; &apos;single&apos;');
    expect(xmlEscape('a & <b> "c"')).toBe('a &amp; &lt;b&gt; &quot;c&quot;');
    expect(xmlEscape('already &amp; escaped')).toBe('already &amp;amp; escaped');
  });
});

/**
 * Per-pack structured data.
 *
 * The homepage shipped `SoftwareApplication` and recorded that /packs/* and
 * /journeys/* were a separate piece of work. This guards the /packs/* half.
 * /journeys/* is deliberately NOT covered: Google's rich-results gallery no
 * longer lists `HowTo`, so whether that markup is worth carrying is a decision
 * and not an omission.
 */
describe('/packs/<pack>/ structured data', () => {
  const packPages = existsSync(join(BUILD_ROOT, 'packs'))
    ? readdirSync(join(BUILD_ROOT, 'packs'), { withFileTypes: true })
        .filter((e) => e.isDirectory())
        .map((e) => join(BUILD_ROOT, 'packs', e.name, 'index.html'))
        .filter((f) => existsSync(f))
    : [];

  const ldOf = (page: string) => {
    const node = doc(page).querySelector('script[type="application/ld+json"]');
    expect(node, `${relative(BUILD_ROOT, page)} carries no ld+json`).not.toBeNull();
    return JSON.parse(node!.textContent ?? '{}');
  };

  it('every emitted pack page carries one', () => {
    // Derived from what the build emitted, never a hardcoded count: two CI
    // failures on the retrofit were stale hardcoded lists, and both were
    // repaired by deriving instead.
    expect(packPages.length).toBeGreaterThan(0);
    for (const page of packPages) {
      expect(ldOf(page)['@type']).toBe('SoftwareApplication');
    }
  });

  it('its url is the page it sits on, absolute', () => {
    for (const page of packPages) {
      const slug = relative(BUILD_ROOT, page).replace(/[/\\]index\.html$/, '');
      const url = ldOf(page).url as string;
      expect(url).toMatch(/^https:\/\//);
      expect(url, `${slug}: structured-data url must name its own page`)
        .toContain(`/${slug.split(/[/\\]/).join('/')}/`);
    }
  });

  it('featureList matches the skills the page actually renders', () => {
    // The failure this catches is drift: a skill added to the pack that never
    // reaches the structured data, or a featureList left behind after a rename.
    // Compared against the RENDERED list rather than against the source
    // frontmatter, so it also fails if the page stops showing what it claims.
    for (const page of packPages) {
      const d = doc(page);
      const rendered = [...d.querySelectorAll('.skill-item')].length;
      const featureList = ldOf(page).featureList as string[];
      expect(Array.isArray(featureList)).toBe(true);
      expect(featureList.length, `${relative(BUILD_ROOT, page)}: featureList vs rendered skills`)
        .toBe(rendered);
      const text = d.body.textContent ?? '';
      for (const feature of featureList) {
        expect(text, `${feature} is in featureList but not on the page`).toContain(feature);
      }
    }
  });

  it('declares the offer the software rich result requires', () => {
    // Google's software rich result needs one of offers / aggregateRating /
    // review. A free price is the only one of the three this repository can
    // state as fact, so if it ever disappears the markup stops qualifying.
    for (const page of packPages) {
      const offers = ldOf(page).offers;
      expect(offers?.['@type']).toBe('Offer');
      expect(offers?.price).toBe('0');
    }
  });
});

/**
 * The paginated `/now/` index.
 *
 * Pagination is only safe here because every release also has a permalink and
 * the feed points at those — see the feed suite above. These guard the
 * properties that make the paging honest: nothing lost, nothing duplicated,
 * one URL per page, and every page reachable without JavaScript.
 */
describe('/now/ pagination', () => {
  const indexPages = () => {
    const pages = [join(BUILD_ROOT, 'now', 'index.html')];
    const dir = join(BUILD_ROOT, 'now', 'page');
    if (existsSync(dir)) {
      for (const e of readdirSync(dir, { withFileTypes: true })) {
        if (e.isDirectory() && existsSync(join(dir, e.name, 'index.html'))) {
          pages.push(join(dir, e.name, 'index.html'));
        }
      }
    }
    return pages;
  };

  it('shows every release exactly once across the pages', () => {
    // The failure this exists for is a slicing off-by-one, which loses or
    // duplicates a release silently — every page still renders and looks fine.
    const projection = JSON.parse(readFileSync(NOW_PROJECTION, 'utf8'));
    const seen: string[] = [];
    for (const page of indexPages()) {
      for (const el of doc(page).querySelectorAll('.now-release')) {
        const id = el.getAttribute('id');
        if (id) seen.push(id);
      }
    }
    expect(seen.length, 'a release is rendered twice or not at all').toBe(new Set(seen).size);
    expect(new Set(seen)).toEqual(
      new Set(projection.groups.map((g: { changelogAnchor: string }) => g.changelogAnchor))
    );
  });

  it('gives the first page exactly one URL', () => {
    // `/now/` and `/now/page/1/` would be the same page at two URLs, which is
    // the inconsistency Google's pagination guidance warns about.
    expect(existsSync(join(BUILD_ROOT, 'now', 'page', '1', 'index.html'))).toBe(false);
  });

  it('every page self-canonicalises to its own URL', () => {
    // Google's current guidance is explicit: "Don't use the first page of a
    // paginated sequence as the canonical page." The older canonicalise-to-page-1
    // and canonicalise-to-View-All advice is from the retired rel=next/prev era.
    for (const page of indexPages()) {
      const href = doc(page)
        .querySelector('link[rel="canonical"]')
        ?.getAttribute('href') ?? '';
      const slug = relative(BUILD_ROOT, page).replace(/[/\\]index\.html$/, '');
      expect(href, `${slug} must canonicalise to itself`).toMatch(
        new RegExp(`/${slug.split(/[/\\\\]/).join('/')}/?$`)
      );
    }
  });

  it('pages link to each other with crawlable anchors, not buttons', () => {
    // Googlebot "doesn't 'click' buttons and generally doesn't trigger
    // JavaScript functions that require user actions", so a load-more control
    // would hide every older release from it. Every target must also exist.
    const pages = indexPages();
    if (pages.length < 2) return expect(pages.length).toBe(1);
    for (const page of pages) {
      const links = [...doc(page).querySelectorAll('.pager__page, .pager__step')];
      expect(links.length, `${relative(BUILD_ROOT, page)} has no pager links`).toBeGreaterThan(0);
      for (const a of links) {
        expect(a.tagName).toBe('A');
        const href = (a.getAttribute('href') ?? '').replace(/^\/agent-ready-repo/, '');
        expect(href, 'a pager link must name a real path').not.toBe('');
        expect(
          existsSync(join(BUILD_ROOT, href, 'index.html')),
          `${href} -> no emitted page`
        ).toBe(true);
      }
    }
  });
});

/**
 * The release archive.
 *
 * Pagination bounded `/now/` but cost archive-wide navigation: each index
 * page's date index can only see its own 20 releases. This page is what can
 * answer "what shipped in August", so the property that matters is
 * completeness — it is the one surface that must never be a subset.
 */
describe('/now/archive/', () => {
  const ARCHIVE = join(BUILD_ROOT, 'now', 'archive', 'index.html');

  it('lists every release exactly once, and every link resolves', () => {
    const projection = JSON.parse(readFileSync(ARCHIVE ? NOW_PROJECTION : NOW_PROJECTION, 'utf8'));
    expect(existsSync(ARCHIVE), 'the archive must be emitted').toBe(true);
    const links = [...doc(ARCHIVE).querySelectorAll('.archive-row__link')].map(
      (a) => (a.getAttribute('href') ?? '').replace(/^\/agent-ready-repo\/now\//, '').replace(/\/$/, '')
    );
    expect(links.length).toBe(new Set(links).size);
    expect(new Set(links)).toEqual(
      new Set(projection.groups.map((g: { changelogAnchor: string }) => g.changelogAnchor))
    );
    for (const slug of links) {
      expect(existsSync(join(BUILD_ROOT, 'now', slug, 'index.html')), `${slug} -> no page`).toBe(true);
    }
  });

  it('groups newest first, by year then month', () => {
    // The projection is descending by date and the buckets are built by
    // first-seen rather than by sorting, so a reordering upstream would show
    // up here rather than silently producing an archive in a different order
    // from the index pages.
    const d = doc(ARCHIVE);
    const years = [...d.querySelectorAll('.archive-year__label')].map((h) => h.textContent?.trim() ?? '');
    expect(years).toEqual([...years].sort().reverse());
    const months = [...d.querySelectorAll('.archive-month')].map(
      (s) => s.querySelector('.archive-month__label')?.id ?? ''
    );
    expect(months.length).toBeGreaterThan(0);
  });

  it('is reachable from every index page', () => {
    // An archive nothing links to is a page that exists and is never found.
    const pageDir = join(BUILD_ROOT, 'now', 'page');
    const indexPages = [
      NOW_PAGE,
      ...(existsSync(pageDir)
        ? readdirSync(pageDir, { withFileTypes: true })
            .filter((e) => e.isDirectory())
            .map((e) => join(pageDir, e.name, 'index.html'))
            .filter((f) => existsSync(f))
        : []),
    ];
    for (const page of indexPages) {
      const link = doc(page).querySelector('a[href$="/now/archive/"]');
      expect(link, `${relative(BUILD_ROOT, page)} does not link to the archive`).not.toBeNull();
    }
  });
});

/**
 * The two growth bounds on `/now/`.
 *
 * Both were notes saying "revisit when…", which is the shape of trigger this
 * surface keeps finding stale — the page reached 120 viewport heights because
 * nobody re-checked one. They are assertions now, so the build reports the
 * threshold instead of a reader remembering it.
 */
describe('/now/ growth bounds', () => {
  it('the pager stays on one row at the supported minimum', () => {
    // Derived, not chosen: measured at 320 the pager list track is 248px and
    // each target is --ds-target-min (24px) with an 8px gap, so 8 slots fit
    // one row — fewer on a middle page, where both step links take room from
    // the same track. The window emits at most 5 numbers and 2 gaps.
    //
    // This fails if someone widens WINDOW. That is the point: WINDOW = 2
    // reaches 9 slots and wraps the pager at 320, which is the defect the
    // window exists to prevent, and it would look fine on a desktop review.
    const MAX_SLOTS = 7;
    const pageDir = join(BUILD_ROOT, 'now', 'page');
    const indexPages = [
      NOW_PAGE,
      ...(existsSync(pageDir)
        ? readdirSync(pageDir, { withFileTypes: true })
            .filter((e) => e.isDirectory())
            .map((e) => join(pageDir, e.name, 'index.html'))
            .filter((f) => existsSync(f))
        : []),
    ];
    for (const page of indexPages) {
      const slots = doc(page).querySelectorAll('.pager__list > li').length;
      expect(
        slots,
        `${relative(BUILD_ROOT, page)}: ${slots} pager slots exceeds the ${MAX_SLOTS} that fit ` +
          'one row at 320. Narrow WINDOW in NowPagination.astro rather than letting it wrap.'
      ).toBeLessThanOrEqual(MAX_SLOTS);
    }
  });

  it('the archive stays under its weight budget', () => {
    // 200 KB, with an origin rather than a guess: the unpaginated /now/ was
    // 235 KB at 120 viewport heights, and that WAS the defect this whole
    // thread repaired. The archive carries links rather than highlights, so
    // it holds far more releases per byte — 59 KB at 156 releases, roughly
    // 3x headroom.
    //
    // When this fails, the remedy is per-month routes (`/now/archive/2026-09/`),
    // NOT a bigger budget. Raising the number would retire the only thing
    // watching the growth this page exists to absorb.
    const BUDGET_BYTES = 200 * 1024;
    const archive = join(BUILD_ROOT, 'now', 'archive', 'index.html');
    expect(existsSync(archive)).toBe(true);
    const bytes = statSync(archive).size;
    expect(
      bytes,
      `the release archive is ${Math.round(bytes / 1024)} KB, over its ${BUDGET_BYTES / 1024} KB ` +
        'budget. Split it into per-month routes; do not raise the budget.'
    ).toBeLessThanOrEqual(BUDGET_BYTES);
  });
});
