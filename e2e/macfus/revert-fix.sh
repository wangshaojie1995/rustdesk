#!/bin/bash
# Base variant: undo the fix, then check the three files are master's (c3fe5efcd) blobs.
set -eu
git apply -R e2e/macfus/fix.patch
test "$(git hash-object src/ipc.rs)" = 16e8590960a7cf3dabe79706c5b273b9e8cefb25
test "$(git hash-object src/ipc/auth.rs)" = 3266e8d9835a25d0b2d5671562a4a5a2d252c005
test "$(git hash-object src/server.rs)" = a25c9cbd88ffa67a8ea9dd96c0fc082e941de6b5
git diff --stat
