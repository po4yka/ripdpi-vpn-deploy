package terraform.policy.porkbun_scope

managed := {"managed_domains": {"value": ["example.com"]}}

record(actions, before, after) := {
  "address": "porkbun_dns_record.this[\"www\"]",
  "type": "porkbun_dns_record",
  "change": {"actions": actions, "before": before, "after": after},
}

test_allow_a_record_in_a_managed_domain {
  result := deny with input as {"variables": managed, "resource_changes": [
    record(["create"], null, {"domain": "example.com", "ttl": 600}),
  ]}
  count(result) == 0
}

test_deny_a_record_outside_the_managed_domains {
  result := deny with input as {"variables": managed, "resource_changes": [
    record(["create"], null, {"domain": "example.org", "ttl": 600}),
  ]}
  count(result) == 1
  contains(concat(" ", result), "\"example.org\" is not in managed_domains")
}

test_deny_deleting_a_record_of_an_unmanaged_domain {
  result := deny with input as {"variables": managed, "resource_changes": [
    record(["delete"], {"domain": "example.org", "ttl": 600}, null),
  ]}
  count(result) == 1
}

test_deny_moving_a_record_out_of_a_managed_domain {
  result := deny with input as {"variables": managed, "resource_changes": [
    record(["delete", "create"], {"domain": "example.com", "ttl": 600}, {"domain": "example.org", "ttl": 600}),
  ]}
  count(result) == 1
}

test_deny_a_ttl_below_the_minimum {
  result := deny with input as {"variables": managed, "resource_changes": [
    record(["update"], {"domain": "example.com", "ttl": 600}, {"domain": "example.com", "ttl": 300}),
  ]}
  count(result) == 1
}

test_ignore_an_unchanged_record {
  result := deny with input as {"variables": managed, "resource_changes": [
    record(["no-op"], {"domain": "example.org", "ttl": 60}, {"domain": "example.org", "ttl": 60}),
  ]}
  count(result) == 0
}

test_ignore_other_resources {
  result := deny with input as {"resource_changes": [{
    "address": "hcloud_server.egress",
    "type": "hcloud_server",
    "change": {"actions": ["create"], "after": {"domain": "example.org", "ttl": 1}},
  }]}
  count(result) == 0
}
