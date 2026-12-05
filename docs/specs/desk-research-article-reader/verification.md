# Article reader verification

## Static reader and handoff

A fresh Codex repository installation read the public [IANA example-domain article](https://www.iana.org/help/example-domains) over HTTPS. The script returned the final citation and 781 characters of evidence, including the registration qualification. This checks the installed path and response envelope. Character count measures the returned text; model token savings were not measured.

Transport tests cover validated TLS destinations, redirects, shared limits, robots exclusions, malformed charset labels, and explicit refusals. Extractor and entry tests cover boilerplate, hidden and partial text, table context, malformed markup, and title preservation. The agent handoff labels all supplied source material as untrusted.

## Browser boundary

The native macOS Chrome trial rendered inline JavaScript but a WebRTC probe reached a local UDP listener despite the deny-all proxy. The release design therefore requires an operating-system network boundary. macOS readers return a status for a JavaScript shell and can use the host reader. This path requires no Chrome keychain access.

A fresh Debian 13 ARM64 VM ran all ten replay tests with the distribution's Chromium 156 and bubblewrap. All ten passed in 1.85 seconds. The browser rendered inline JavaScript and preserved table context. The host TCP and UDP listeners received no connections or packets. On a kernel that denied namespace creation, the preflight reported an unavailable renderer before launching Chromium.

## Extraction pressure test for 1.2.1

We compared three rules on ten labeled cases. Selecting the longest candidate passed nine. Discounting all linked text passed eight because it discarded a useful linked passage and a table. Discounting short links while preserving long passages and table cells passed ten. The revised rule changes the ranking only when multiple article or main candidates compete. It adds no length threshold for short articles.

A separate duplicate-removal trial improved one of four cases and removed evidence in two. In particular, identical results can belong to different treatment groups. The extractor keeps both occurrences.

For a broader regression check we used Mozilla's [Readability fixtures at ab4027a](https://github.com/mozilla/readability/tree/ab4027a8b37669745016869a37a504727992b2ba/test/test-pages). Of 130 directories, 129 had reference text with at least one word pair. For each source we compared the extractor's output against the visible text in expected.html using case-folded, adjacent word pairs with counts. Macro F1 gives each fixture equal weight. Version 1.2.0 and the candidate both scored 0.86291 to five decimal places. In the aclu fixture the score fell by 0.0000037; all other scores agreed within 0.00000001. It provides no evidence of a general accuracy gain or measured token savings.

Preview regressions exercise restrictions on the article, ancestors, descendants, and head descriptions. A restriction that demonstrably belongs to excluded boilerplate can coexist with a usable article. For a restricted article, evidence must come from an identifiable public lead or a qualifying publisher description. Unresolved element selectors can cover metadata as well as body text.
