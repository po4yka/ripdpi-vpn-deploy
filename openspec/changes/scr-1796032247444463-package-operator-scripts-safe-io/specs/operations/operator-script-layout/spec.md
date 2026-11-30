## Purpose

Keep every operator entry-point path in `scripts/` stable while operator
libraries move into one importable package, and give operator code one shared
implementation of private atomic writes, JSON duplicate-key refusal and HTTP
redirect refusal.

## ADDED Requirements

### Requirement: REQ-SCRIPT-ENTRY-PATHS — Entry-point paths stay stable

Every file in `scripts/` that the inventory at the base commit classifies as an
entry point MUST keep its path, its name and its command-line interface.
A Make target, workflow, cron line, systemd unit, document, skill, role,
Terraform file or `vpnd` command that calls such a file MUST work without an
edit.

#### Scenario: a library moves into the package

- **WHEN** a migration step moves a library module into the package
- **THEN** no entry-point path changes, and every caller kind listed in the inventory runs the same command as before

### Requirement: REQ-SCRIPT-LIBRARY-PACKAGE — Operator libraries are imported by name

The shared safe-I/O and HTTP primitives and new shared operator library code
MUST live in one package directory under `scripts/` that has an
`__init__.py`. An existing top-level library MAY stay where it is. An operator
entry point MUST import a package module by its import name. A production script MUST NOT load a package
module by file path. A file that Ansible copies to a node MUST NOT import the
package.

#### Scenario: an entry point uses a shared module

- **WHEN** an operator runs an entry point as `python3 scripts/<entry>.py` or through its Make target
- **THEN** the entry point imports the package module from the checkout without an install step or an environment variable

#### Scenario: a node-copied file

- **WHEN** Ansible copies a `scripts/` file to a node
- **THEN** that file runs without the package being present on the node

### Requirement: REQ-SAFE-PRIVATE-WRITE — One durable private write

The shared write primitive MUST write to a new randomly named temporary file in
the target directory, MUST refuse a symbolic link as target or parent, MUST set
the requested mode on the open descriptor, MUST fsync the file before
publication and the directory after it, and MUST remove the temporary file when
any step fails.

#### Scenario: replace publication

- **WHEN** a caller writes bytes with mode 0600 and replace publication
- **THEN** the target holds exactly those bytes with mode 0600, and no temporary file remains in the directory

#### Scenario: failure during write

- **WHEN** the write fails after the temporary file exists
- **THEN** the target is unchanged and no temporary file remains

#### Scenario: planted symbolic link

- **WHEN** the target name or its parent directory is a symbolic link
- **THEN** the primitive refuses and writes nothing through the link

### Requirement: REQ-SAFE-PUBLISH-MODES — Caller selects how a write is published

Publication MUST replace the target or refuse an existing target, as the
caller selects. A separate create-new primitive MUST refuse an existing target.
Both primitives MUST accept an optional directory descriptor for the parent and
MUST return the status of the published file.

#### Scenario: no-replace publication

- **WHEN** a caller selects no-replace publication and the target exists
- **THEN** the primitive refuses and the existing target keeps its content

#### Scenario: create-new primitive

- **WHEN** a caller uses the create-new primitive and the target exists
- **THEN** the primitive refuses and the existing target keeps its content

### Requirement: REQ-SAFE-JSON-UNIQUE — Duplicate JSON keys are refused without the key

The shared JSON object hook MUST refuse an object that repeats a key, MUST raise
the error class that the caller selects, and MUST NOT put the key in the error
message.

#### Scenario: repeated key

- **WHEN** a caller parses an object with a repeated key and selects its own error class
- **THEN** that error class is raised and its message does not contain the key

### Requirement: REQ-SAFE-NO-REDIRECT — Redirects are refused

The shared HTTP opener MUST refuse every redirect response. When the caller
selects an error class, the opener MUST raise that class; otherwise it MUST
raise the `urllib` HTTP error for the redirect status.

#### Scenario: redirect from a local server

- **WHEN** a local test server answers with a 3xx status and a `Location` header
- **THEN** the opener does not send a request to the location and raises the selected error

### Requirement: REQ-SCRIPT-TEST-LOADER — One shared loader for hyphenated scripts

Tests MUST be able to load a repository file that has no import name through
one shared helper. Each call MUST return a new module object, and the helper
MUST register the module in `sys.modules` only when the caller asks for it.

#### Scenario: two loads of one script

- **WHEN** two tests load the same hyphenated script and one test changes a module attribute
- **THEN** the other test sees the original attribute
