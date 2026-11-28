package terraform.policy.porkbun_scope

# record_stays_in_a_managed_domain, record_ttl_meets_the_minimum
#
# The Porkbun root (terraform/ops/porkbun) owns records only for the domains in
# var.managed_domains. A change that creates, updates or deletes a record of
# any other domain, or sets a TTL below Porkbun's 600-second minimum, is refused
# before apply even if the root's variable validation was bypassed.

managed_domains := {domain | domain := input.variables.managed_domains.value[_]}

changed_record[rc] {
  rc := input.resource_changes[_]
  rc.type == "porkbun_dns_record"
  rc.change.actions[_] != "no-op"
}

record_domains[[rc, domain]] {
  changed_record[rc]
  domain := rc.change.after.domain
}

record_domains[[rc, domain]] {
  changed_record[rc]
  domain := rc.change.before.domain
}

deny[msg] {
  record_domains[[rc, domain]]
  not managed_domains[domain]

  msg := sprintf("resource %q: domain %q is not in managed_domains", [rc.address, domain])
}

deny[msg] {
  changed_record[rc]
  ttl := rc.change.after.ttl
  ttl < 600

  msg := sprintf("resource %q: ttl %v is below the 600-second minimum", [rc.address, ttl])
}
