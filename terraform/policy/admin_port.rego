package terraform.policy.admin_port

import data.terraform.policy.firewall

ssh_port := sprintf("%v", [input.variables.ssh_port.value])

admin_ports := {ssh_port, "3389"}

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "upcloud_firewall_rules"
  rule := rc.change.after.firewall_rule[_]
  rule.action == "accept"
  rule.direction == "in"
  firewall.tcp_protocol(object.get(rule, "protocol", null))
  firewall.upcloud_is_world(rule)
  port := admin_ports[_]
  firewall.upcloud_port_contains(rule, port)

  msg := sprintf(
    "resource %q: firewall rule allows TCP/%s from world; SSH must be restricted to allowed_ssh_cidrs",
    [rc.address, port],
  )
}

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "scaleway_instance_security_group"
  rule := rc.change.after.inbound_rule[_]
  rule.action == "accept"
  firewall.tcp_protocol(object.get(rule, "protocol", null))
  firewall.world_cidr(object.get(rule, "ip_range", null))
  port := admin_ports[_]
  firewall.scaleway_port_contains(rule, port)

  msg := sprintf(
    "resource %q: Scaleway security-group rule allows TCP/%s from world; SSH must be restricted to allowed_ssh_cidrs",
    [rc.address, port],
  )
}

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "hcloud_firewall"
  rule := rc.change.after.rule[_]
  rule.direction == "in"
  firewall.tcp_protocol(object.get(rule, "protocol", null))
  firewall.hcloud_is_world(rule)
  port := admin_ports[_]
  firewall.port_contains(object.get(rule, "port", null), port)

  msg := sprintf(
    "resource %q: hcloud firewall rule allows TCP/%s from world; SSH must be restricted to allowed_ssh_cidrs",
    [rc.address, port],
  )
}

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "vultr_firewall_rule"
  firewall.tcp_protocol(object.get(rc.change.after, "protocol", null))
  firewall.vultr_is_world(rc.change.after)
  port := admin_ports[_]
  firewall.port_contains(object.get(rc.change.after, "port", null), port)

  msg := sprintf(
    "resource %q: vultr firewall rule allows TCP/%s from world; SSH must be restricted to allowed_ssh_cidrs",
    [rc.address, port],
  )
}
