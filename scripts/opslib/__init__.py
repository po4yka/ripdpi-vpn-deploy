"""Shared operator library code, imported by name from the scripts directory.

Entry points stay at the top of scripts/ and import this package as
`from opslib import <module>`. Files that Ansible copies to a node must not
import it, because Ansible copies them without the package.
"""
