variable "managed_domains" {
  description = "Porkbun domains whose DNS records this root owns. A record for any other domain is refused."
  type        = list(string)
  nullable    = false

  validation {
    condition     = length(var.managed_domains) > 0 && length(distinct(var.managed_domains)) == length(var.managed_domains)
    error_message = "managed_domains must list at least one domain, each once."
  }

  # The provider derives a record's subdomain by dropping the last two labels,
  # so only registrable two-label names import and read back correctly.
  validation {
    condition     = alltrue([for domain in var.managed_domains : can(regex("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.[a-z]{2,63}$", domain))])
    error_message = "Each managed domain must be a lowercase two-label name such as example.com."
  }
}

variable "records" {
  description = "DNS records keyed by a stable record ID. Record content, including node addresses, comes from the ops repository tfvars."
  type = map(object({
    domain    = string
    subdomain = optional(string, "")
    type      = string
    content   = string
    ttl       = optional(number, 600)
    prio      = optional(number, 0)
  }))
  default  = {}
  nullable = false

  validation {
    condition     = alltrue([for key in keys(var.records) : can(regex("^[a-z0-9][a-z0-9_-]{0,63}$", key))])
    error_message = "Record IDs must be lowercase letters, digits, '-' or '_', at most 64 characters."
  }

  validation {
    condition     = alltrue([for record in values(var.records) : contains(var.managed_domains, record.domain)])
    error_message = "Every record must belong to a domain in managed_domains."
  }

  validation {
    condition     = alltrue([for record in values(var.records) : contains(["A", "AAAA", "CNAME", "MX", "TXT", "NS", "ALIAS", "SRV", "TLSA", "CAA", "HTTPS", "SVCB"], record.type)])
    error_message = "Record type must be one the provider supports (A, AAAA, CNAME, MX, TXT, NS, ALIAS, SRV, TLSA, CAA, HTTPS, SVCB)."
  }

  validation {
    condition     = alltrue([for record in values(var.records) : record.subdomain == "" || record.subdomain == "*" || can(regex("^(\\*\\.)?([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9])?)(\\.[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9])?)*$", record.subdomain))])
    error_message = "Subdomain must be empty (the domain itself), '*', or lowercase DNS labels without the domain."
  }

  validation {
    condition     = alltrue([for record in values(var.records) : record.ttl >= 600 && floor(record.ttl) == record.ttl && record.prio >= 0 && floor(record.prio) == record.prio])
    error_message = "TTL must be a whole number of at least 600 seconds (Porkbun's minimum), and prio a whole number of at least 0."
  }

  validation {
    condition     = alltrue([for record in values(var.records) : length(trimspace(record.content)) > 0])
    error_message = "Record content must not be empty."
  }
}
