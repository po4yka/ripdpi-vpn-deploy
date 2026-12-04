package terraform.policy.egress_address

deny[msg] {
  rc := input.resource_changes[_]
  rc.type == "hcloud_primary_ip"
  not rc.change.after.auto_delete == false

  msg := sprintf("resource %q: a retained primary IP must set auto_delete = false", [rc.address])
}
