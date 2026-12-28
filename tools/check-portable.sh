#!/bin/bash
# check-portable.sh PROGRAM GLIBC: fails when PROGRAM needs a newer glibc than GLIBC, a library
# other than glibc, or a processor with more than plain x86-64.
set -euo pipefail

program=$1 allowed=$2

newest=$(objdump -T "$program" | grep -o 'GLIBC_[0-9.]*' | sed 's/GLIBC_//' | sort -Vu | tail -1)
echo "newest glibc symbol: $newest (allowed: $allowed)"
[ "$(printf '%s\n' "$newest" "$allowed" | sort -V | tail -1)" = "$allowed" ]

libraries=$(objdump -p "$program" | awk '$1 == "NEEDED" { print $2 }')
echo "libraries: ${libraries//$'\n'/ }"
if grep -vE '^(libc|libm|ld-linux-x86-64)\.so\.[0-9]+$' <<< "$libraries"; then
  echo "needs a library that is not part of glibc"; exit 1
fi

# `tzcnt` is not in the list: without BMI a processor runs it as `bsf`, and compilers use it that way.
newer=$(objdump -d --no-show-raw-insn "$program" | awk '{ print $2 }' | sort -u |
  grep -xE 'v[a-z0-9]+|andn|bextr|bls[a-z]+|bzhi|mulx|pdep|pext|rorx|sarx|shlx|shrx|lzcnt|popcnt|movbe|crc32[a-z]*|pshufb|palignr|pcmp[ei]str[im]|ptest|pmulld|pblend[a-z]+|pextr[bdq]|pinsr[bdq]|aes[a-z0-9]+|pclmul[a-z]*|sha(1|256)[a-z0-9]+' |
  grep -vxE 'verr|verw' || true)
if [ -n "$newer" ]; then echo "needs a newer processor for: ${newer//$'\n'/ }"; exit 1; fi
echo "uses only plain x86-64 instructions"
