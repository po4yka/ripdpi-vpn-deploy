# ANS-1796397696058626: Remove the ignored subscription bootstrap directory setting

## Objective

The subscription-host role no longer carries the unread `subscription.bootstrap_dir` default and refuses an inventory that still sets it.

## Ownership

`ansible/roles/subscription-host/defaults/main.yml`, `ansible/roles/subscription-host/tasks/enable.yml`, `ansible/roles/subscription-host/CLAUDE.md`, the role's unit tests. One writer.

## Verification

Planning: `./taskctl validate` and strict OpenSpec validation. Implementation: the role's unit test for the refusal and `make molecule-test ROLE=subscription-host`.

## Execution

- [ ] ANS-1796397738172150 Delete the bootstrap_dir default, refuse a non-empty value at role entry, add the refusal test and record the removal in the role notes #chore !low @item:ANS-1796397696058626
