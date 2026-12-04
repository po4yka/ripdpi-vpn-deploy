package terraform.policy.secondary_ip

opt_in := input.variables.additional_public_ip.value == true

deny[msg] {
  not opt_in
  rc := input.resource_changes[_]
  rc.type == "upcloud_server"
  after := rc.change.after

  public_ifaces := [ni |
    ni := after.network_interface[_]
    ni.type == "public"
    ni.ip_address_family == "IPv4"
  ]
  count(public_ifaces) > 1

  msg := sprintf(
    "resource %q: has %d public IPv4 interfaces; set additional_public_ip = true to allow a secondary public IP",
    [rc.address, count(public_ifaces)],
  )
}

deny[msg] {
  not opt_in
  rc := input.resource_changes[_]
  rc.type == "scaleway_instance_ip"
  startswith(rc.address, "scaleway_instance_ip.honeypot_ipv4")
  rc.change.actions[_] == "create"

  msg := sprintf(
    "resource %q: allocating a secondary public IP (scaleway_instance_ip.honeypot_ipv4) requires additional_public_ip = true",
    [rc.address],
  )
}

deny[msg] {
  not opt_in
  rc := input.resource_changes[_]
  rc.type == "hcloud_floating_ip"
  startswith(rc.address, "hcloud_floating_ip.honeypot_ipv4")
  rc.change.actions[_] == "create"

  msg := sprintf(
    "resource %q: allocating a secondary public IP (hcloud_floating_ip) requires additional_public_ip = true",
    [rc.address],
  )
}

deny[msg] {
  not opt_in
  rc := input.resource_changes[_]
  rc.type == "vultr_instance_ipv4"
  rc.change.actions[_] == "create"

  msg := sprintf(
    "resource %q: allocating a secondary public IP (vultr_instance_ipv4) requires additional_public_ip = true",
    [rc.address],
  )
}
