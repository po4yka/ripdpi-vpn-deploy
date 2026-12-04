package terraform.policy.porkbun_scope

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
