# Article reader verification

## Static reader and handoff

A fresh Codex repository installation read the public [IANA example-domain article](https://www.iana.org/help/example-domains) over HTTPS. The script returned the final citation and 781 characters of evidence, including the registration qualification. This checks the installed path and response envelope. Character count measures the returned text; model token savings were not measured.

Transport tests cover validated TLS destinations, redirects, shared limits, robots exclusions, malformed charset labels, and explicit refusals. Extractor and entry tests cover boilerplate, hidden and partial text, table context, malformed markup, and title preservation. The agent handoff labels all supplied source material as untrusted.

## Browser boundary

The native macOS Chrome trial rendered inline JavaScript but a WebRTC probe reached a local UDP listener despite the deny-all proxy. The release design therefore requires an operating-system network boundary. macOS readers return a status for a JavaScript shell and can use the host reader. This path requires no Chrome keychain access.

A fresh Debian 13 ARM64 VM ran all ten replay tests with the distribution's Chromium 156 and bubblewrap. All ten passed in 1.85 seconds. The browser rendered inline JavaScript and preserved table context. The host TCP and UDP listeners received no connections or packets. On a kernel that denied namespace creation, the preflight reported an unavailable renderer before launching Chromium.
