#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
cc="${MINGW_CC:-i686-w64-mingw32-gcc}"
cxx="${MINGW_CXX:-i686-w64-mingw32-g++}"
if [[ -z "${MINGW_CC:-}" ]] && ! command -v "$cc" >/dev/null; then cc="$cc-posix"; fi
if [[ -z "${MINGW_CXX:-}" ]] && ! command -v "$cxx" >/dev/null; then cxx="$cxx-posix"; fi
for tool in "$cc" "$cxx"; do
    if ! command -v "$tool" >/dev/null; then
        echo "Install MinGW-w64 i686 C and C++ compilers or set MINGW_CC and MINGW_CXX." >&2
        exit 1
    fi
done
mkdir -p ../build
tmp="$(mktemp -d ../build/runtime.XXXXXXXX)"
trap 'rm -f -- "$tmp/plugin.o" "$tmp/controller.o" "$tmp/ViewPose.dll"; rmdir -- "$tmp"' EXIT
flags=(-Wall -Wextra -O2 -fno-strict-aliasing)
"$cc" "${flags[@]}" -std=c11 -c plugin.c -o "$tmp/plugin.o"
"$cxx" "${flags[@]}" -std=c++17 -fno-exceptions -fno-rtti -c controller.cpp -o "$tmp/controller.o"
"$cc" -shared -s -static-libgcc -Wl,--no-insert-timestamp -o "$tmp/ViewPose.dll" \
    "$tmp/plugin.o" "$tmp/controller.o" -luser32
mv -- "$tmp/ViewPose.dll" ../build/ViewPose.dll
echo 'Built build/ViewPose.dll'
