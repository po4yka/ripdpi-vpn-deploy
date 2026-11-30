## Purpose

Caller data that enters the `Makefile` through command-line assignments or the
environment reaches the operator program as literal data. One declaration per
goal states what the goal accepts, one shared implementation enforces it before
Make can expand the data, and a drift check keeps the declaration and the file
in agreement.

## ADDED Requirements

### Requirement: REQ-MAKE-INPUT-DECLARED — One declaration per goal

Every Make goal that accepts caller data MUST have one declaration of its
accepted command-line inputs, its goal arity and its credential use. Before any
makefile line refers to a caller variable, the goal MUST refuse each
command-line or override-origin variable that the declaration does not list,
and a second goal when the declaration requires one. A refusal MUST name the
goal and MUST NOT print the refused value.

#### Scenario: Undeclared command-line variable

- **WHEN** an operator runs `make recovery ACTION=status RECOVERY_MANIFEST=/private/a SHELL=/private/b`
- **THEN** Make exits non-zero before it runs a recipe, and the target program is not started

#### Scenario: Second goal in the same invocation

- **WHEN** a caller runs a one-goal declared goal together with `help`
- **THEN** Make exits non-zero and neither goal's recipe runs

### Requirement: REQ-MAKE-INPUT-LITERAL — Declared inputs stay literal

A declared input value MUST reach the target program byte for byte as data. A
value that contains `$(shell ...)`, `$$(...)`, a quote followed by a shell
command, or a backtick substitution MUST NOT execute at makefile parse time, at
recipe expansion, or when Make builds a recipe environment, for both a
command-line and an environment origin.

#### Scenario: Hostile spelling in a declared path

- **WHEN** a caller passes `CLIENT='$(shell touch MARKER)'` to a client-emission goal whose program is a recording stub
- **THEN** `MARKER` does not exist, and either the stub records the exact value or Make refuses the value under REQ-MAKE-INPUT-CHARSET before it starts the stub

#### Scenario: Original variable left in the recipe environment

- **WHEN** a goal copies a caller variable to a literal variable
- **THEN** the original variable is not exported to any recipe, so the export cannot expand it

### Requirement: REQ-MAKE-INPUT-CHARSET — Uniform literal-character refusal

Every declared goal MUST refuse a declared input value that contains `$`, `'`,
`"` or a backtick, whatever its origin. The check MUST read the value without a
Make expansion, MUST run before the recipe, and MUST NOT print the value.

#### Scenario: Quote in a declared input

- **WHEN** a caller runs `make recovery ACTION=status RECOVERY_MANIFEST="/private/a'; touch MARKER"`
- **THEN** Make exits non-zero, `MARKER` does not exist, and the target program is not started

### Requirement: REQ-MAKE-INPUT-CREDENTIALS — Credentials come only from the environment

Each credentialed goal MUST declare its own set of credential variable names.
The goal MUST refuse every name in its set whose origin is not `environment` or
`undefined`, and MUST pass an environment-origin credential to its program
without a Make expansion. A credential name MUST NOT also be a declared input
of any goal.

#### Scenario: Credential on the command line

- **WHEN** a caller runs a credentialed goal with `UPCLOUD_TOKEN=x` on the command line
- **THEN** Make exits non-zero before it runs a recipe and does not print the value

#### Scenario: Ambient credential with Make syntax

- **WHEN** the environment holds a credential whose value contains `$(shell touch MARKER)`
- **THEN** `MARKER` does not exist and the program receives the exact value

### Requirement: REQ-MAKE-INPUT-CONTROL — Uniform Make control handoff

Every declared goal MUST unexport `MAKEFLAGS`, `MFLAGS`, `MAKEFILES` and
`GNUMAKEFLAGS` and MUST clear `MAKEOVERRIDES` before its recipe runs, so that a
child `make` or program receives no caller command-line variable through Make's
recursion channel.

#### Scenario: Child process environment

- **WHEN** a declared goal runs a recording stub that prints its environment names
- **THEN** none of the four Make control variables is present

### Requirement: REQ-MAKE-INPUT-DRIFT — Inventory drift check

A credential-free unit test MUST derive the goal-group inventory from the
`Makefile` and MUST fail when a goal group copies, exports or checks caller
input outside the shared implementation, when a declaration and its goal group
disagree, when a credential origin check names a variable outside the goal's
credential set, or when a credential name is also a declared input. The test
MUST run in the existing unit-test CI lane.

#### Scenario: Hand-written boundary added

- **WHEN** a change adds a new goal group with its own `$(value ...)` copy and `$(origin ...)` check
- **THEN** the drift test fails and names the goal group

### Requirement: REQ-MAKE-INPUT-SURFACE — Operator surface compatibility

The operator invocation MUST stay `make <goal> K=V`. `make help` and the
generated `docs/reference/make-targets.md` MUST NOT change except for deliberate
text edits. Each target program MUST receive the same argv for every valid
invocation that the existing tests exercise, and `vpnd` MUST keep passing its
`K=V` words without change.

#### Scenario: Valid invocation after migration

- **WHEN** `tests/unit/test_recovery_make.py` runs against the migrated `recovery` goal
- **THEN** the stub receives the same argv as before the migration and the test passes unchanged

### Requirement: REQ-MAKE-INPUT-MAKE-VERSION — GNU Make 4.x floor

`mise.toml` MUST pin a GNU Make 4.x release. The `Makefile` MUST refuse to run
any goal under a GNU Make whose major version is below 4, before it reads any
caller variable, and the refusal MUST name the pinned toolchain as the fix.

#### Scenario: Operator machine default Make

- **WHEN** an operator runs `/usr/bin/make help` with GNU Make 3.81
- **THEN** Make exits non-zero and the message names `mise install` and the mise-provided `make`

### Requirement: REQ-MAKE-INPUT-STEPWISE — Reversible migration steps

Each migration step MUST move one goal group, MUST keep every existing Make
boundary test passing, and MUST be reversible by reverting its commit alone. A
test whose asserted refusal text changes MUST change in the same step, with the
reason in the commit message.

#### Scenario: Rollback of one migrated group

- **WHEN** one migrated group is reverted to its hand-written block
- **THEN** the drift test names that group, and the other groups and their tests are unaffected
