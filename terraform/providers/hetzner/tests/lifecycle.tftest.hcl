# Asserts on the Hetzner server resources and inventory-facing outputs.

mock_provider "hcloud" {
  mock_resource "hcloud_server" {
    defaults = { id = "1001", ipv4_address = "203.0.113.10", ipv6_address = "2001:db8::10" }
  }
  mock_resource "hcloud_firewall" {
    defaults = { id = "2001" }
  }
  mock_resource "hcloud_ssh_key" {
    defaults = { id = "3001" }
  }
}

variables {
  server_name           = "vpn-test"
  location              = "hel1"
  server_type           = "cpx22"
  image                 = "debian-13"
  admin_ssh_public_keys = ["ssh-ed25519 AAAATESTKEY test@harness"]
  allowed_ssh_cidrs     = ["203.0.113.42/32"]
  build_env             = "test"
  public_listeners = [
    { name = "xray", protocol = "tcp", port = 443 },
    { name = "xray-fallback", protocol = "tcp", port = 2053 },
    { name = "nginx-xhttp", protocol = "tcp", port = 8443 },
    { name = "hysteria", protocol = "udp", port = 443 },
    { name = "amneziawg", protocol = "udp", port = 51820 },
  ]
}

# Shared test state exercises an actual mock apply followed by a plan.
run "create_node" {
  command = apply

  assert {
    condition     = terraform_data.admin_user.output == var.admin_user
    error_message = "Creation must record the administrator username guard."
  }

  assert {
    condition     = hcloud_server.vpn.firewall_ids == toset([tonumber(hcloud_firewall.vpn.id)])
    error_message = "The Hetzner server must attach its firewall at creation."
  }
}

run "unchanged_identity" {
  command = plan

  assert {
    condition     = hcloud_server.vpn.id != ""
    error_message = "Unchanged administrator identity must retain the node."
  }
}

# A migrated tfvars file lists the existing key alone; the plan must not touch the node.
run "single_key_list_keeps_node" {
  command = plan

  variables {
    admin_ssh_public_keys = ["ssh-ed25519 AAAATESTKEY test@harness"]
  }

  assert {
    condition     = hcloud_server.vpn.id != ""
    error_message = "A single-entry key list must retain the node."
  }
}

# Adding a key (for example the CI key) after the first entry updates cloud-init and
# baseline only. The provider receives the first key, so the node stays.
run "second_key_keeps_node" {
  command = plan

  variables {
    admin_ssh_public_keys = ["ssh-ed25519 AAAATESTKEY test@harness", "ssh-ed25519 AAAACIKEY ci@harness"]
  }

  assert {
    condition     = hcloud_server.vpn.id != ""
    error_message = "Adding a second key must retain the node."
  }
}

# The comment and the trailing newline are metadata: the registered key keeps its text.
run "edited_comment_keeps_identity" {
  command = plan

  variables {
    admin_ssh_public_keys = ["ssh-ed25519 AAAATESTKEY renamed label\n"]
  }

  assert {
    condition     = hcloud_ssh_key.admin.public_key == "ssh-ed25519 AAAATESTKEY test@harness"
    error_message = "Editing a key comment must retain the registered key and the node."
  }
}

run "changed_key_body_is_refused" {
  command = plan

  variables {
    admin_ssh_public_keys = ["ssh-ed25519 AAAACHANGEDKEY test@harness"]
  }

  expect_failures = [hcloud_ssh_key.admin]
}
