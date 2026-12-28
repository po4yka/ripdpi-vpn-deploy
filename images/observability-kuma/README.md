# Private observer image

This image keeps Uptime Kuma 2.5.13 and its published application files. It updates
security fixes through the committed production dependency lock and exact Debian
package versions. It retains only the unchanged upstream SQLite native binding,
not its old JavaScript dependency tree. Optional packages and build-only package
managers are not installed in the runtime. The unused Apprise/Python and SQLite
CLI packages are removed; the Node SQLite binding remains. Cloudflared is absent: administration
must stay private.

`cheerio` declares `parse5` 7, which has no fixed release, so the overrides select
the fixed `parse5` 8 parser, tree adapter and stream together. That line is
ESM-only: the CommonJS `cheerio` build loads it through `require()` of ES modules,
which the Node version in the base image supports. The DOM packages move together
to `domhandler` 6, so that `cheerio` and the parser share one set of node classes.
`domutils` has no fixed 3.x release, and version 4 does not export `isTag`, which
`cheerio-select` and `css-select` call. `domutils-adapter` adds that function to the
fixed release, which stays in the lock as `domutils-esm`, so audits and image scans
still see its real version. The runtime check renders a status page through this
path. Remove the overrides and the adapter when a published `cheerio` accepts the
fixed `parse5` and `domutils`.

The fleet uses only `push` monitors and Telegram notifications. The manifest omits
seven packages that the server never loads. It replaces the client libraries of
unused monitor and notification types with `unavailable-client`: database, message
queue, gRPC, SNMP, RADIUS, SFTP, game, browser, Globalping and Nostr clients. A
monitor or notification of such a type fails with a message that names this image
limit; the server and the other monitors continue. To enable a type, replace its
`file:unavailable-client` entry with a pinned version and update the lock.
`.npmrc` installs the replacement as a directory. A symbolic link leaves the base
image files visible to layer scanners. Keep an override only while `npm audit`
or the compatibility of a retained package needs it.

The upstream health probe is rebuilt with Go 1.27.5 and normal TLS verification.
`LICENSE.upstream` covers the upstream files. The Dockerfile pins both base image
indexes. The publisher builds each native architecture, loads SQLite, and rejects
fixed HIGH/CRITICAL findings before publishing. Runtime roles consume only the
verified architecture digests, never the build tag. An image update also requires
the role's quiesced encrypted backup and isolated application restore test.

The role pins the runnable child manifest for each architecture. The publisher
retains the attested index as provenance and verifies that the published child
has the same image configuration as the locally scanned build.
