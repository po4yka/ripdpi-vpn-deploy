# A mock apply followed by plans: the login block is creation-time identity.
# The provider replaces the server on any login change, so a plan must keep the
# stored login unless the username or the key type and body change.

mock_provider "upcloud" {}

variables {
  server_name           = "vpn-test"
  zone                  = "fi-hel1"
  plan                  = "1xCPU-2GB"
  storage_template      = "01000000-0000-4000-8000-000020030200"
  admin_ssh_public_keys = ["ssh-ed25519 AAAATESTKEY test@harness"]
  allowed_ssh_cidrs     = ["203.0.113.42/32"]
  public_listeners = [
    { name = "xray", protocol = "tcp", port = 443 },
  ]
}

run "create_node" {
  command = apply

  assert {
    condition     = upcloud_server.vpn.login[0].user == "deploy" && upcloud_server.vpn.login[0].keys == tolist(["ssh-ed25519 AAAATESTKEY test@harness"])
    error_message = "Creation must register the administrator and the first key."
  }
}

run "edited_comment_keeps_identity" {
  command = plan

  variables {
    admin_ssh_public_keys = ["ssh-ed25519 AAAATESTKEY renamed label\n", "ssh-ed25519 AAAACIKEY ci@harness"]
  }

  assert {
    condition     = upcloud_server.vpn.login[0].keys == tolist(["ssh-ed25519 AAAATESTKEY test@harness"])
    error_message = "Editing a key comment must keep the stored login block, which the provider would otherwise replace the server for."
  }
}

run "changed_key_body_is_refused" {
  command = plan

  variables {
    admin_ssh_public_keys = ["ssh-ed25519 AAAACHANGEDKEY test@harness"]
  }

  expect_failures = [upcloud_server.vpn]
}

run "changed_admin_user_is_refused" {
  command = plan

  variables {
    admin_user = "replacement-admin"
  }

  expect_failures = [upcloud_server.vpn]
}
