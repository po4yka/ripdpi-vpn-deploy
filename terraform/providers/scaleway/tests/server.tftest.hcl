mock_provider "scaleway" {}

variables {
  server_name           = "vpn-test"
  zone                  = "pl-waw-1"
  server_type           = "DEV1-S"
  image                 = "ubuntu_noble"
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

run "site_root_has_a_bounded_block_storage_cost" {
  command = plan

  assert {
    condition = (
      scaleway_instance_server.vpn.root_volume[0].size_in_gb == 20
      && scaleway_instance_server.vpn.root_volume[0].volume_type == "sbs_volume"
      && scaleway_instance_server.vpn.root_volume[0].sbs_iops == 5000
      && scaleway_instance_server.vpn.root_volume[0].delete_on_termination
    )
    error_message = "The site root must explicitly use 20 GB Block Storage 5K and retire with its instance"
  }
}

run "root_storage_rejects_fractional_capacity" {
  command = plan

  variables {
    root_size_gb = 20.5
  }

  expect_failures = [var.root_size_gb]
}

run "server_cloud_init_user_data_is_wired" {
  command = plan

  variables {
    ssh_port = 2222
  }

  assert {
    condition = (
      strcontains(scaleway_instance_server.vpn.user_data["cloud-init"], "provisioned_by=cloud-init")
      && strcontains(scaleway_instance_server.vpn.user_data["cloud-init"], "build_env=test")
      && strcontains(scaleway_instance_server.vpn.user_data["cloud-init"], "ssh-ed25519 AAAATESTKEY test@harness")
      && strcontains(scaleway_instance_server.vpn.user_data["cloud-init"], "--ssh-port 2222")
      && one([
        for item in yamldecode(scaleway_instance_server.vpn.user_data["cloud-init"]).write_files : item
        if item.path == "/usr/local/libexec/vpn-bootstrap-sshd-ownership.py"
      ]).encoding == "b64"
      && base64decode(one([
        for item in yamldecode(scaleway_instance_server.vpn.user_data["cloud-init"]).write_files : item.content
        if item.path == "/usr/local/libexec/vpn-bootstrap-sshd-ownership.py"
      ])) == file("${path.module}/../../shared/bootstrap-sshd-ownership.py")
    )
    error_message = "scaleway_instance_server user_data must carry the SSH port and exact embedded ownership helper"
  }
}

run "server_defaults_to_reserved_dual_stack_addresses" {
  command = plan

  assert {
    condition = (
      length(scaleway_instance_ip.ipv4) == 1
      && length(scaleway_instance_ip.ipv6) == 1
      && scaleway_instance_ip.ipv4[0].type == "routed_ipv4"
      && scaleway_instance_ip.ipv6[0].type == "routed_ipv6"
    )
    error_message = "Default Scaleway deploy must attach reserved routed IPv4 and IPv6 addresses"
  }
}

run "outputs_preserve_inventory_contract" {
  command = plan

  assert {
    condition = (
      output.admin_user == "deploy"
      && output.ssh_port == 22
      && output.server_hostname == "vpn-test"
      && output.zone == "pl-waw-1"
      && output.honeypot_ipv4 == null
    )
    error_message = "Inventory-facing outputs must stay compatible with the shared provider contract"
  }
}

run "server_ipv6_output_is_null_when_ipv6_disabled" {
  command = plan

  variables {
    enable_ipv6 = false
  }

  assert {
    condition     = output.server_ipv6 == null
    error_message = "server_ipv6 output must be null when enable_ipv6=false"
  }
}

run "server_no_secondary_public_ip_by_default" {
  command = plan

  assert {
    condition     = length(scaleway_instance_ip.honeypot_ipv4) == 0
    error_message = "Default deploy must not allocate the honeypot IPv4"
  }
}

run "server_secondary_public_ip_when_honeypot_enabled" {
  command = plan

  variables {
    additional_public_ip = true
  }

  assert {
    condition = (
      length(scaleway_instance_ip.honeypot_ipv4) == 1
      && scaleway_instance_ip.honeypot_ipv4[0].type == "routed_ipv4"
    )
    error_message = "additional_public_ip=true must allocate a routed honeypot IPv4"
  }
}

run "service_ipv4_defaults_to_the_primary_address" {
  command = plan

  assert {
    condition = (
      length(scaleway_instance_ip.service_ipv4) == 0
      && output.service_ipv4 == output.server_ipv4
      && length(output.service_ipv4_addresses) == 0
    )
    error_message = "Without service generations the primary IPv4 must remain the client endpoint"
  }
}

run "service_ipv4_generations_attach_movable_addresses" {
  command = plan

  variables {
    service_ipv4_generations = ["g1", "g2"]
  }

  override_resource {
    target = scaleway_instance_ip.ipv4[0]
    values = { id = "fr-par-1/ip-primary", address = "203.0.113.10" }
  }

  override_resource {
    target = scaleway_instance_ip.service_ipv4["g1"]
    values = { id = "fr-par-1/ip-g1", address = "198.51.100.11" }
  }

  override_resource {
    target = scaleway_instance_ip.service_ipv4["g2"]
    values = { id = "fr-par-1/ip-g2", address = "198.51.100.12" }
  }

  assert {
    condition = (
      length(scaleway_instance_ip.service_ipv4) == 2
      && scaleway_instance_ip.service_ipv4["g2"].type == "routed_ipv4"
      && contains(scaleway_instance_server.vpn.ip_ids, "fr-par-1/ip-g1")
      && contains(scaleway_instance_server.vpn.ip_ids, "fr-par-1/ip-g2")
      && contains(scaleway_instance_server.vpn.ip_ids, "fr-par-1/ip-primary")
      && output.service_ipv4 == "198.51.100.12"
      && jsonencode(output.service_ipv4_addresses) == jsonencode(["198.51.100.11", "198.51.100.12"])
      && output.server_ipv4 == "203.0.113.10"
    )
    error_message = "Service generations must attach routed IPv4s to the server and publish the newest one as the client endpoint"
  }
}

run "service_ipv4_generations_are_bounded" {
  command = plan

  variables {
    service_ipv4_generations = ["G1"]
  }

  expect_failures = [var.service_ipv4_generations]
}

run "stateful_provider_preserves_unconstrained_nat_output" {
  command = plan
  assert {
    condition     = output.nat_source_port_range == ""
    error_message = "Stateful provider filtering must preserve ordinary guest NAT source-port selection."
  }
}

run "server_rejects_debian12_without_nft_destroy" {
  command = plan

  variables {
    image = "debian_bookworm"
  }

  expect_failures = [var.image]
}

run "verification_binds_the_provider_instance" {
  command = plan

  override_resource {
    target = scaleway_instance_server.vpn
    values = { id = "123456" }
  }

  assert {
    condition     = output.server_instance_sha256 == sha256("123456")
    error_message = "Verification must identify the provider instance."
  }
}
