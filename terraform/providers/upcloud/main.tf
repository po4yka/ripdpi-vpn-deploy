locals {
  bootstrap_key = regex("^[^ ]+ [^ ]+", trimspace(var.admin_ssh_public_keys[0]))

  base_user_data = templatefile("${path.module}/../../shared/cloud-init.yaml.tftpl", {
    admin_user                  = var.admin_user
    admin_ssh_public_keys       = var.admin_ssh_public_keys
    ssh_port                    = var.ssh_port
    build_env                   = var.build_env
    bootstrap_ssh_ownership_b64 = filebase64("${path.module}/../../shared/bootstrap-sshd-ownership.py")
  })
  base_cloud_config = yamldecode(local.base_user_data)
  user_data = var.ci_ssh_seed == null ? local.base_user_data : "#cloud-config\n${yamlencode(merge(local.base_cloud_config, {
    write_files = concat(local.base_cloud_config.write_files, [{
      path        = "/usr/local/libexec/vpn-bootstrap-ssh-seed.py"
      owner       = "root:root"
      permissions = "0700"
      encoding    = "b64"
      content     = filebase64("${path.module}/../../shared/bootstrap-ssh-seed.py")
    }])
    runcmd = [["sh", "-c", "/usr/bin/python3 -I -B /usr/local/libexec/vpn-bootstrap-ssh-seed.py --filesystem-uuid ${var.ci_ssh_seed.filesystem_uuid} --public-key-sha256 ${var.ci_ssh_seed.host_public_key_sha256} && { ${local.base_cloud_config.runcmd[0][2]}; }"]]
  }))}"

  # Labels are intentionally minimal to limit provider-side fingerprinting.
  # role and provisioner are omitted — they identify the workload type to
  # a cloud provider's analytics pipeline. managed_by and env are kept for
  # cost-allocation and operational filtering.
  base_labels = merge(var.labels, {
    managed_by = "terraform"
    env        = var.build_env
  })
}

resource "terraform_data" "ssh_port" {
  input = var.ssh_port
}

resource "upcloud_server" "vpn" {
  hostname = var.server_name
  zone     = var.zone
  plan     = var.plan

  # UpCloud's Public & Utility firewall is stateless. Keep it disabled on a
  # fresh node until cloud-init and Ansible have installed and verified the
  # guest stateful firewall; promotion is then an explicit in-place update.
  firewall = var.enable_provider_firewall

  cpu = null
  mem = null

  metadata  = true
  user_data = local.user_data

  template {
    encrypt = var.ci_ssh_seed == null ? null : true
    storage = var.storage_template
    size    = var.storage_size_gb
    tier    = startswith(var.plan, "STARTER-") || startswith(var.plan, "DEV-") ? "standard" : "maxiops"
    title   = "${var.server_name}-root"

    dynamic "backup_rule" {
      for_each = var.enable_backups ? [1] : []
      content {
        interval  = "daily"
        time      = "0300"
        retention = 7
      }
    }
  }

  dynamic "storage_devices" {
    for_each = upcloud_storage.ci_ssh_seed
    content {
      storage          = storage_devices.value.id
      address          = "virtio"
      address_position = "1"
      type             = "disk"
    }
  }

  dynamic "storage_devices" {
    for_each = upcloud_storage.observer_backup
    content {
      storage          = storage_devices.value.id
      address          = "virtio"
      address_position = "2"
      type             = "disk"
    }
  }

  network_interface {
    type              = "public"
    ip_address_family = "IPv4"
  }

  dynamic "network_interface" {
    for_each = var.enable_ipv6 ? [1] : []
    content {
      type              = "public"
      ip_address_family = "IPv6"
    }
  }

  # Optional secondary public interface for honeypot / per-IP isolation.
  # Enable via `additional_public_ip = true` in the env tfvars; the
  # honeypot role binds to this address via group_vars when populated.
  dynamic "network_interface" {
    for_each = var.additional_public_ip ? [1] : []
    content {
      type              = "public"
      ip_address_family = "IPv4"
    }
  }

  network_interface {
    type = "utility"
  }

  login {
    user            = var.admin_user
    keys            = [var.admin_ssh_public_keys[0]]
    create_password = false
  }

  labels = local.base_labels

  lifecycle {
    precondition {
      condition     = var.node_purpose == "observer" ? var.observer_backup_size_gb == 10 : var.observer_backup_size_gb == 0
      error_message = "An observer requires its approved separate 10 GB backup disk; VPN nodes cannot request it."
    }
    prevent_destroy = true
    replace_triggered_by = [
      terraform_data.ssh_port,
    ]
    # The provider replaces the server on any login change. Keep the stored
    # block and refuse an identity change below; the key comment is metadata.
    ignore_changes = [
      user_data,
      template[0].title,
      login,
    ]
    postcondition {
      condition = try(
        self.login[0].user == var.admin_user
        && regex("^[^ ]+ [^ ]+", trimspace(self.login[0].keys[0])) == local.bootstrap_key,
        false,
      )
      error_message = "Bootstrap administrator identity differs from the requested username or first key; provision a replacement node instead of adopting divergent identity."
    }
  }
}

resource "upcloud_floating_ip_address" "service_ipv4" {
  for_each = toset(var.service_ipv4_generations)

  zone        = var.zone
  access      = "public"
  family      = "IPv4"
  mac_address = [for ni in upcloud_server.vpn.network_interface : ni.mac_address if ni.type == "public" && ni.ip_address_family == "IPv4"][0]
}
