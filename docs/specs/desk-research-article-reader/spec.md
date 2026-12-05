# Parent-side article retrieval

- **Status:** Implementing
- **Depends on:** none
- **Plan:** [Implementation plan](plan.md)

- **Risk triggers:** security-boundary, structural-interface

## Terminal Intent

`code`

The parent research session reads a known public article URL once and hands a bounded passage to its child. Quick mode retains its host-only budget. The reader requires Python's standard library and can use an existing local Chrome or Chromium for a JavaScript shell.

## Acceptance Criteria

- [ ] AC-0001: An ordinary public HTTPS article produces the established raw retriever envelope and a citation for its final URL. Extract meaningful headings, paragraphs and table context locally. Exclude markup, navigation, scripts, recognized ad containers and content marked hidden by HTML, inline styles or simple embedded CSS selectors. Static extraction cannot compute the full external CSS cascade. Bound both source input and model-facing output, and identify truncation.
- [ ] AC-0002: Classify empty pages, previews, denials and challenge pages honestly. Only a public JavaScript shell qualifies for one browser attempt. Missing Chrome or an unsuccessful render yields a concise status. No credentials, real profiles or access-control bypass.
- [ ] AC-0003: Treat URLs, redirects, subresources and page code as untrusted. Validate network destinations including resolved addresses and bound retrieval time, bytes and renderer lifetime. Keep browser sandboxing enabled. Fail closed when isolation cannot be provided.
- [ ] AC-0004: Script-enabled research routes known articles through the parent before child dispatch. The child consumes available evidence without opening the same URL again by default. Hosts without this capability retain the existing host-reader path.

## Testing Strategy

Exercise HTML fixtures including tables, nested boilerplate, partial content and JavaScript. Drive the CLI, validate its JSON and test redirect and private-address restrictions. Verify an installed browser with a controlled fixture, and record any platform or network limitations.

## Research basis

Crawlee's adaptive result checker motivates spending a browser launch only on a failed static extraction with evidence of a public shell. Trafilatura separates metadata and main-text extraction and supports deliberate retention of tables. Mozilla Readability similarly separates article identification from presentation. Scrapy separates download controls from parsing. These patterns require no new runtime library.

[Crawlee](https://crawlee.dev/js/api/playwright-crawler/interface/AdaptivePlaywrightCrawlerOptions) · [Trafilatura](https://trafilatura.readthedocs.io/en/latest/corefunctions.html) · [Readability](https://github.com/mozilla/readability) · [Scrapy](https://docs.scrapy.org/en/latest/topics/downloader-middleware.html)

## Agent Rules

Only public HTTPS on port 443 is supported. Revalidate every hop and bind TLS with the original hostname to the approved public address. Reject embedded credentials, internal and special-use addresses and redirects outside this policy. Honor applicable robots exclusions; user refusals, 401, 403, 429, subscription gates and challenges are terminal for this reader. No user profile, credentials, arbitrary executable path, proxy inheritance, shell interpolation, or sandbox-disabling flags.

The browser runs only where a verified OS or host isolation boundary prevents access to private networks, host files and credentials. A disposable profile alone is insufficient. Browser subrequests and redirects must meet the same destination policy. Allow a single rendered result only for the verified final document identity. If navigation changes that identity, return metadata only. All received text remains untrusted evidence.

Bound the whole attempt to 30 seconds, five redirects, 2 MiB per document and 24,000 characters of evidence. Bound subrequests, aggregate transfer, subprocess output and process lifetime, including descendants. Detect controls with structured page and response evidence; ordinary discussion of restrictions remains readable. Attach heading and table labels to selected passages. Report partial output explicitly.

## Changelog

- Drafted the public article reader and its browser fallback.
