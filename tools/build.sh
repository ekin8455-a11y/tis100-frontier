#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
sha=$(cat simulator.sha)
luajit_sha=b82d612fe6d4d9901e63cb9fb9d7ddd201b03180
dir=".cache/$sha"
bin="$dir/build/TIS-100-CXX"
stamp="$dir/build/checksums"
if test -x "$bin" && test -f "$stamp" && sha256sum --check --status "$stamp"; then
  exit 0
fi

fetch() {
  git init -q "$1"
  if test "$(git -C "$1" rev-parse --verify -q HEAD)" = "$3"; then
    return 0
  fi
  git -C "$1" fetch -q --depth=1 "$2" "$3"
  git -C "$1" checkout -q --detach FETCH_HEAD
}

luajit="$PWD/.cache/luajit-$luajit_sha"
fetch "$luajit" https://github.com/LuaJIT/LuaJIT.git "$luajit_sha"
make -C "$luajit/src" -j2 BUILDMODE=static libluajit.a

fetch "$dir" https://github.com/killerbee13/TIS-100-CXX.git "$sha"
git -C "$dir" submodule update --init --depth=1 kblib tclap sol2
cmake -S "$dir" -B "$dir/build" -DCMAKE_BUILD_TYPE=Release -DTIS_ENABLE_DEBUG=OFF \
  -DTIS_ENABLE_LUA=ON -DLUAJIT_INCLUDE_DIR="$luajit/src" -DLUAJIT_LIB="$luajit/src/libluajit.a"
# A restored executable can be newer than the objects even when it is stale.
rm -f "$bin"
cmake --build "$dir/build" --target TIS-100-CXX -j2
sha256sum tools/build.sh "$bin" > "$stamp"
