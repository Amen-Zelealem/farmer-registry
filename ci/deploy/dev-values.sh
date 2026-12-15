# Download the same reviewed environment overlay for both New Dev entry points.
fetch_dev_values() {
  local output=$1 pin url digest
  pin=$(GUARD_SCRIPT=ci/deploy/oan_chart.py guard values-url dev) || return
  read -r url digest <<< "$pin"
  curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 --output "$output" "$url" || return
  if [[ "$(sha256sum "$output" | cut -d ' ' -f 1)" != "$digest" ]]; then
    echo 'New Dev environment values checksum mismatch' >&2
    return 1
  fi
}
