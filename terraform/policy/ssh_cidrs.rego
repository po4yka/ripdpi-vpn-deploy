package terraform.policy.ssh_cidrs

import data.terraform.policy.firewall

allowed_cidrs := {cidr | cidr := input.variables.allowed_ssh_cidrs.value[_]}

ssh_port := sprintf("%v", [input.variables.ssh_port.value])

valid_ssh_port {
  port := input.variables.ssh_port.value
  is_number(port)
  port == floor(port)
  port >= 1
  port <= 65535
}

deny[msg] {
  rc := input.resource_changes[_]
  {"upcloud_firewall_rules", "hcloud_firewall", "vultr_firewall_rule", "scaleway_instance_security_group"}[rc.type]
  not valid_ssh_port
  msg := "SSH plan port must be a known integer within 1..65535"
}

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "upcloud_firewall_rules"
  rule := rc.change.after.firewall_rule[_]
  rule.action == "accept"
  rule.direction == "in"
  firewall.tcp_protocol(object.get(rule, "protocol", null))
  firewall.upcloud_port_contains(rule, ssh_port)

  source := object.get(rule, "source_address_start", "")
  not upcloud_interval_allowed(rule)

  msg := sprintf(
    "resource %q: SSH allow rule source %q is not in var.allowed_ssh_cidrs",
    [rc.address, source],
  )
}

source_allowed(source) {
  not firewall.world_cidr(source)
  allowed_cidrs[source]
}

source_allowed(source) {
  not firewall.world_cidr(source)
  cidr := allowed_cidrs[_]
  net.cidr_contains(cidr, source)
}

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "scaleway_instance_security_group"
  rule := rc.change.after.inbound_rule[_]
  rule.action == "accept"
  firewall.tcp_protocol(object.get(rule, "protocol", null))
  firewall.scaleway_port_contains(rule, ssh_port)
  not source_allowed(object.get(rule, "ip_range", ""))

  msg := sprintf(
    "resource %q: Scaleway SSH rule source CIDR %q is not in var.allowed_ssh_cidrs",
    [rc.address, object.get(rule, "ip_range", "<omitted>")],
  )
}

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "hcloud_firewall"
  rule := rc.change.after.rule[_]
  rule.direction == "in"
  firewall.tcp_protocol(object.get(rule, "protocol", null))
  firewall.port_contains(object.get(rule, "port", null), ssh_port)
  source_ip := rule.source_ips[_]
  not source_allowed(source_ip)

  msg := sprintf(
    "resource %q: hcloud SSH rule source IP %q is not in var.allowed_ssh_cidrs",
    [rc.address, source_ip],
  )
}

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "hcloud_firewall"
  rule := rc.change.after.rule[_]
  rule.direction == "in"
  firewall.tcp_protocol(object.get(rule, "protocol", null))
  firewall.port_contains(object.get(rule, "port", null), ssh_port)
  count({source | source := object.get(rule, "source_ips", [])[_]}) == 0

  msg := sprintf("resource %q: hcloud SSH rule has unrestricted source_ips", [rc.address])
}

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "vultr_firewall_rule"
  firewall.tcp_protocol(object.get(rc.change.after, "protocol", null))
  firewall.port_contains(object.get(rc.change.after, "port", null), ssh_port)
  cidr := firewall.vultr_cidr(rc.change.after)
  not vultr_source_allowed(rc.change.after, cidr)

  msg := sprintf(
    "resource %q: vultr SSH rule source CIDR %q is not in var.allowed_ssh_cidrs",
    [rc.address, cidr],
  )
}

vultr_source_allowed(rule, cidr) {
  not firewall.vultr_is_world(rule)
  source_allowed(cidr)
}

upcloud_interval_allowed(rule) {
  start := object.get(rule, "source_address_start", "")
  end := object.get(rule, "source_address_end", start)
  start != ""
  start != null
  end != ""
  end != null
  cidr := allowed_cidrs[_]
  net.cidr_contains(cidr, start)
  net.cidr_contains(cidr, end)
}
