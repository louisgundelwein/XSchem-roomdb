#!/usr/bin/env bash
# Ubuntu 24.04 dependencies for the shared editor and public corpus gates.
set -euo pipefail
sudo apt-get update
sudo apt-get install -y build-essential cmake git pkg-config capnproto libcapnp-dev \
  libssl-dev zlib1g-dev flex bison gawk tcl tcl-dev tk tk-dev libcairo2-dev \
  libxpm-dev libxrender-dev libxcb1-dev libx11-dev libjpeg-dev xvfb xauth bubblewrap
