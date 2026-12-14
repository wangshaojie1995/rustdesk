#!/bin/bash
# Base variant: undo the fix, then check the three files are master's (8405eaedb, with #17589) blobs.
set -eu
git apply -R e2e/macfus/fix.patch
test "$(git hash-object src/ipc.rs)" = 16e8590960a7cf3dabe79706c5b273b9e8cefb25
test "$(git hash-object src/ipc/auth.rs)" = 34d4e8b66c22b794103597c5805279037ec143e5
test "$(git hash-object src/server.rs)" = a25c9cbd88ffa67a8ea9dd96c0fc082e941de6b5
git diff --stat
