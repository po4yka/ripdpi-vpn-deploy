mock_provider "porkbun" {
  mock_resource "porkbun_dns_record" {
    defaults = { id = 5001, notes = "" }
  }
}

variables {
  managed_domains = ["example.com", "example.net"]
  records = {
    apex-a = {
      domain  = "example.com"
      type    = "A"
      content = "203.0.113.10"
    }
    www-cname = {
      domain    = "example.com"
      subdomain = "www"
      type      = "CNAME"
      content   = "example.com"
      ttl       = 3600
    }
    mail-mx = {
      domain  = "example.net"
      type    = "MX"
      content = "mail.example.net"
      prio    = 10
    }
  }
}

run "records_follow_the_map" {
  command = apply

  assert {
    condition     = length(porkbun_dns_record.this) == 3 && porkbun_dns_record.this["apex-a"].subdomain == "" && porkbun_dns_record.this["apex-a"].ttl == 600
    error_message = "Each record key must create one record; an omitted subdomain is the domain itself and the TTL defaults to 600."
  }

  assert {
    condition     = porkbun_dns_record.this["www-cname"].ttl == 3600 && porkbun_dns_record.this["mail-mx"].prio == 10 && porkbun_dns_record.this["mail-mx"].domain == "example.net"
    error_message = "Explicit TTL, priority and domain must pass through unchanged."
  }

  assert {
    condition     = sort(keys(output.record_ids)) == tolist(["apex-a", "mail-mx", "www-cname"]) && alltrue([for id in values(output.record_ids) : id == 5001])
    error_message = "record_ids must map every record key to its Porkbun record ID."
  }
}

run "refuses_an_unmanaged_domain" {
  command = plan

  variables {
    records = {
      stray = {
        domain  = "example.org"
        type    = "A"
        content = "203.0.113.11"
      }
    }
  }

  expect_failures = [var.records]
}

run "refuses_a_ttl_below_the_minimum" {
  command = plan

  variables {
    records = {
      short = {
        domain  = "example.com"
        type    = "TXT"
        content = "v=test"
        ttl     = 300
      }
    }
  }

  expect_failures = [var.records]
}

run "refuses_an_unsupported_type" {
  command = plan

  variables {
    records = {
      ptr = {
        domain  = "example.com"
        type    = "PTR"
        content = "example.com"
      }
    }
  }

  expect_failures = [var.records]
}

run "refuses_a_subdomain_with_the_domain" {
  command = plan

  variables {
    records = {
      fqdn = {
        domain    = "example.com"
        subdomain = "www.example.com."
        type      = "A"
        content   = "203.0.113.12"
      }
    }
  }

  expect_failures = [var.records]
}

run "refuses_a_multi_label_domain" {
  command = plan

  variables {
    managed_domains = ["example.co.uk"]
    records         = {}
  }

  expect_failures = [var.managed_domains]
}

run "refuses_a_repeated_domain" {
  command = plan

  variables {
    managed_domains = ["example.com", "example.com"]
    records         = {}
  }

  expect_failures = [var.managed_domains]
}
