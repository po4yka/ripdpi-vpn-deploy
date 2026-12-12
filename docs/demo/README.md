# docs/demo — recipient page preview

`index.html` previews a sing-box recipient page with example data and a QR placeholder. The Python CLI renders [the Jinja template](../../vpnd/templates/recipient.html) for the active grant format. Use `vpnd share <client> --token-stdin --qr` with a protected token source. Publish the printed generation directory separately through `vpn.share_bundles` to serve the page at `/share/<token>/`.
