# vpnd/python-delivery Specification

Covers: `vpnd/pyproject.toml`, `scripts/install-vpnd.sh`, `scripts/check-vpnd-install.sh`, `.github/workflows/_python-vpnd.yml`

## Purpose
Deliver and verify the complete Python CLI while removing authored Rust and
retaining trusted installation, test coverage and dependency integrity.
## Requirements
### Requirement: REQ-PYDELIVERY-INSTALL — Supported Python installation

The project MUST supply a repository launcher and an installer that runs the
CLI from the checkout, with one version authority and hash-locked runtime
dependencies. The project MUST NOT publish packages or release archives.
Installation MUST validate Python 3.12, retain the supported Linux/macOS
x86_64/arm64 surfaces and PREFIX/root guards, and check the new environment and
command before it replaces the launcher. Failed installations MUST retain the
last usable installed command.

#### Scenario: Install without Rust

- **WHEN** the installer runs from a checkout into a disposable prefix with Cargo/rustc unavailable
- **THEN** the installed vpnd runs outside the checkout with the checkout's templates, docs and version
- **AND** its environment holds exactly the packages of the runtime lock

#### Scenario: Dependency or source failure

- **WHEN** a dependency fails its hash or the checkout's CLI does not start
- **THEN** installation fails and the previous launcher and environment stay unchanged

### Requirement: REQ-PYDELIVERY-TESTS — Exhaustive assertion and property transfer
Every baseline Rust test function, inline module test, property, regression
seed, snapshot and Rust-dependent Python contract assertion MUST map to an
executed Python equivalent before Rust removal.

#### Scenario: Reject incomplete transfer and retain every platform check
- **WHEN** the test transfer is checked before Rust removal
- **THEN** A checked transfer manifest
  MUST reject unmapped/new baseline cases, absent target node IDs, skips and
  weakened assertions. Generated properties and mutation checks MUST continue;
  compiler checks MUST be replaced by relevant Python validation, not claimed
  as runtime parity. All four platform test partitions MUST run their relevant
  positive and failure cases.

#### Scenario: A test is lost during migration

- **WHEN** a baseline case lacks a destination or its destination is skipped
- **THEN** the transfer gate fails and Rust retirement remains blocked

### Requirement: REQ-PYDELIVERY-INTEGRITY — Dependency integrity

Runtime inputs MUST stay pinned and hash-verified. Required CI MUST install the
checkout, run the installed command and compare the installed packages with the
lock. Dependency-policy and mutation failures MUST remain failures rather than
empty successful lanes.

#### Scenario: Dependency mismatch

- **WHEN** the declared dependencies, the runtime lock and the installed packages disagree
- **THEN** required CI fails

### Requirement: REQ-PYDELIVERY-RETIRE — Complete active Rust retirement

After Python behavior and test parity pass, active Rust source, Cargo
manifests/locks/configuration, toolchain pins, compiler hooks, CI consumers,
build lanes and Rust-specific scripts MUST be removed or replaced.
Normal Make check MUST succeed without Cargo or
rustc. Historical task/spec/release records and operator-owned local files MUST
remain intact. No permanent dual implementation or Rust fallback is permitted.

#### Scenario: Credential-free post-retirement gate

- **WHEN** a fresh checkout runs its complete source/install gate with Rust tools absent
- **THEN** all required Python and existing infrastructure checks execute and no active invocation attempts to use Rust

### Requirement: REQ-PYDELIVERY-ROLLBACK — Whole-checkout recovery

Recovery MUST select an earlier revision of the checkout and run the installer
again, without introducing mixed Python/Rust runtime paths, rewriting operator
state or publishing rewritten history.

#### Scenario: Revision rejected during acceptance

- **WHEN** a revision of vpnd fails acceptance
- **THEN** the operator checks out the previous revision, runs the installer and undoes no configuration or state migration
