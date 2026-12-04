locals {
  bootstrap_key = regex("^[^ ]+ [^ ]+", trimspace(var.admin_ssh_public_keys[0]))

  user_data = templatefile("${path.module}/../../shared/cloud-init.yaml.tftpl", {
    admin_user                  = var.admin_user
    admin_ssh_public_keys       = var.admin_ssh_public_keys
    ssh_port                    = var.ssh_port
    build_env                   = var.build_env
    bootstrap_ssh_ownership_b64 = filebase64("${path.module}/../../shared/bootstrap-sshd-ownership.py")
  })

  base_tags = distinct(concat(
    ["terraform", var.build_env],
    [for key, value in var.labels : "${key}:${value}"],
  ))
}

resource "terraform_data" "ssh_port" {
  input = var.ssh_port
}

resource "terraform_data" "admin_user" {
  input = var.admin_user
}

resource "terraform_data" "admin_ssh_public_key" {
  input = sha256(local.bootstrap_key)
}

resource "vultr_ssh_key" "admin" {
  name    = "${var.server_name}-${var.admin_user}"
  ssh_key = local.bootstrap_key
}

resource "vultr_firewall_group" "vpn" {
  description = "${var.server_name} vpn ingress"

  lifecycle {
    precondition {
      condition     = length(local.effective_public_listeners) > 0
      error_message = "public_listeners resolves to an empty set; set public_listeners explicitly or opt into the historical defaults with use_legacy_public_listeners = true."
    }
  }
}

resource "vultr_instance" "vpn" {
  region = var.region
  plan   = var.plan
  os_id  = var.os_id

  label             = var.server_name
  hostname          = var.server_name
  ssh_key_ids       = [vultr_ssh_key.admin.id]
  firewall_group_id = vultr_firewall_group.vpn.id
  user_data         = local.user_data
  enable_ipv6       = var.enable_ipv6
  backups           = var.enable_backups ? "enabled" : "disabled"
  tags              = local.base_tags

  dynamic "backups_schedule" {
    for_each = var.enable_backups ? [true] : []
    content {
      type = "daily"
      hour = 3
    }
  }

  lifecycle {
    prevent_destroy = true
    replace_triggered_by = [
      terraform_data.ssh_port,
      terraform_data.admin_user,
      terraform_data.admin_ssh_public_key,
    ]
    ignore_changes = [
      user_data,
      os_id,
    ]
    postcondition {
      condition     = self.os_id == var.os_id
      error_message = "os_id differs from the existing node's OS; an in-place change reinstalls the server. Keep the node's os_id or provision a replacement node."
    }
    postcondition {
      condition = try(
        yamldecode(self.user_data).users[length(yamldecode(self.user_data).users) - 1].name == var.admin_user
        && regex("^[^ ]+ [^ ]+", trimspace(tolist(yamldecode(self.user_data).users[length(yamldecode(self.user_data).users) - 1].ssh_authorized_keys)[0])) == local.bootstrap_key,
        false,
      )
      error_message = "Bootstrap administrator identity differs from the requested username or first key; provision a replacement node instead of adopting divergent identity."
    }
  }
}

resource "vultr_instance_ipv4" "honeypot" {
  count = var.additional_public_ip ? 1 : 0

  instance_id = vultr_instance.vpn.id
  reboot      = true
}

resource "vultr_reserved_ip" "service_ipv4" {
  for_each = toset(var.service_ipv4_generations)

  region      = var.region
  ip_type     = "v4"
  label       = "${var.server_name}-service-${each.key}"
  instance_id = vultr_instance.vpn.id
}
