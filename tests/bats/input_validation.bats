#!/usr/bin/env bats

@test "new-client rejects shell metacharacters before reading secrets" {
  run env SOPS_FILE=/definitely/missing ./scripts/new-client.sh 'phone;touch /tmp/should-not-exist'
  [ "$status" -ne 0 ]
  [[ "$output" == *"client name must contain"* ]]
  [ ! -e /tmp/should-not-exist ]
}

@test "fleet rotation reads a plan path as an argv value" {
  plan="$BATS_TEST_TMPDIR/plan;not-executed.yaml"
  cp tests/fixtures/fleet-plan-sample.yaml "$plan"
  run ./scripts/fleet-rotate.sh --plan "$plan" --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" == *"plan id=2026-05-test-rotation"* ]]
}

@test "Make passes client values as one argv argument" {
  marker="$BATS_TEST_TMPDIR/make-client-injection"
  run make emit-singbox "CLIENT=phone;touch $marker"
  [ "$status" -ne 0 ]
  [ ! -e "$marker" ]
}

@test "operator cron installs standalone protocol monitor without warm spare" {
  config="$BATS_TEST_TMPDIR/liveness.yaml"
  printf '%s\n' 'schema_version: 2' > "$config"

  run env \
    LIVENESS_CONFIG="$config" \
    SOPS_FILE="$BATS_TEST_TMPDIR/prod.secrets.sops.yaml" \
    SOPS_AGE_KEY_FILE="$BATS_TEST_TMPDIR/age.key" \
    OPERATOR_PATH=/custom/bin:/usr/bin:/bin \
    ./scripts/install-operator-crons.sh --dry-run

  [ "$status" -eq 0 ]
  [[ "$output" == *"make monitor-protocol-liveness"* ]]
  [[ "$output" != *"make watch-spare"* ]]
  [[ "$output" == *"$config"* ]]
  [[ "$output" == *"$BATS_TEST_TMPDIR/prod.secrets.sops.yaml"* ]]
  [[ "$output" == *"$BATS_TEST_TMPDIR/age.key"* ]]
  [[ "$output" == *'PATH="/custom/bin:/usr/bin:/bin"'* ]]
}

@test "operator cron refuses cron and shell syntax in environment selectors" {
  config="$BATS_TEST_TMPDIR/liveness.yaml"
  printf '%s\n' 'schema_version: 2' > "$config"
  for name in PROVIDER ENV WARM_SPARE_ENV PAYLOAD_THROTTLE_HOST; do
    for value in 'prod;touch /tmp/x' 'prod%x' 'prod x'; do
      run env LIVENESS_CONFIG="$config" WARM_SPARE_ENV=spare "$name=$value" \
        ./scripts/install-operator-crons.sh --dry-run
      [ "$status" -ne 0 ]
      [[ "$output" == *"$name must"* ]]
      [[ "$output" != *"$value"* ]]
    done
  done
}

@test "operator cron accepts an IPv6 payload-throttle host" {
  run env PAYLOAD_THROTTLE_HOST=2001:db8::9 ./scripts/install-operator-crons.sh --dry-run

  [ "$status" -eq 0 ]
  [[ "$output" == *"HOST=2001:db8::9 "* ]]
}

@test "operator cron writes payload-throttle log under owner state dir, not /tmp" {
  run env PAYLOAD_THROTTLE_HOST=203.0.113.9 ./scripts/install-operator-crons.sh --dry-run

  [ "$status" -eq 0 ]
  [[ "$output" == *"probe-payload-throttle"* ]]
  [[ "$output" != *">>/tmp/"* ]]
  [[ "$output" == *"payload-throttle.log"* ]]
}

@test "operator cron dry run creates no state directories" {
  state="$BATS_TEST_TMPDIR/custom-state"
  run env PAYLOAD_THROTTLE_HOST=203.0.113.9 XDG_STATE_HOME="$state" ./scripts/install-operator-crons.sh --dry-run

  [ "$status" -eq 0 ]
  [ ! -e "$state" ]
}
