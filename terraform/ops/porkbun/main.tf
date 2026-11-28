# DNS records of the managed Porkbun domains. Registration, transfers,
# nameservers and DNSSEC stay out of this root.
resource "porkbun_dns_record" "this" {
  for_each = var.records

  domain    = each.value.domain
  subdomain = each.value.subdomain
  type      = each.value.type
  content   = each.value.content
  ttl       = each.value.ttl
  prio      = each.value.prio
}
