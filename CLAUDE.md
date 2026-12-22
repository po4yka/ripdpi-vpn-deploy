@AGENTS.md

## Claude Code

`AGENTS.md` above is the canonical project guidance; keep this file to Claude-specific additions.

`.claude/settings.json` holds attribution and file permission rules only (`tests/unit/test_agent_instructions.py` refuses any other key). It disables commit and PR attribution. It denies Claude's file-reading tools the local operator kit's private keys (`secrets/local/keys/`), recovery material and state backups, `.env`, `*.tfstate`, decrypted secrets files (`*.secrets.yaml`, `*.secrets.yml`, `*.sops.yaml.dec`, `*.sops.json.dec`) and blue-green's temporary secrets directory. The rest of the kit stays readable, so keep keys and recovery material out of it.

The deny list matches file names: it misses a custom `VPN_SECRETS_FILE` path with another name and does not cover every shell or subprocess read, so the plaintext-secrets hard rule still applies to all commands.
