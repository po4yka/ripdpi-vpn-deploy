output "server_instance_sha256" {
  value       = sha256(vultr_instance.vpn.id)
  description = "Identity of this server generation for per-node verification."
}

output "server_ipv4" {
  value       = vultr_instance.vpn.main_ip
  description = "Public IPv4 address (primary)."
}

output "server_ipv6" {
  value       = var.enable_ipv6 && vultr_instance.vpn.v6_main_ip != "" ? vultr_instance.vpn.v6_main_ip : null
  description = "Public IPv6 address (may be null if disabled)."
}

output "honeypot_ipv4" {
  value       = try(vultr_instance_ipv4.honeypot[0].ip, null)
  description = "Secondary public IPv4 used by the honeypot when additional_public_ip = true. Null when not allocated."
}

output "service_ipv4_addresses" {
  value       = [for name in var.service_ipv4_generations : vultr_reserved_ip.service_ipv4[name].subnet]
  description = "Movable client-traffic IPv4 addresses attached to the instance, in generation order. Empty when the main IPv4 carries client traffic."
}

output "service_ipv4" {
  value       = length(var.service_ipv4_generations) > 0 ? vultr_reserved_ip.service_ipv4[var.service_ipv4_generations[length(var.service_ipv4_generations) - 1]].subnet : vultr_instance.vpn.main_ip
  description = "Client endpoint IPv4: the newest service address, or the main IPv4 when none is attached."
}

output "admin_user" {
  value = var.admin_user
}

output "ssh_port" {
  value       = var.ssh_port
  description = "Effective SSH listener port."
}

output "server_hostname" {
  value = vultr_instance.vpn.hostname
}

output "zone" {
  value       = vultr_instance.vpn.region
  description = "Provider-specific zone/region/location identifier."
}

output "public_listeners" {
  value       = local.effective_public_listeners
  description = "Canonical public listener contract enforced by the provider firewall."
}

output "nat_source_port_range" {
  value       = ""
  description = "No provider-edge source-port translation constraint."
}
