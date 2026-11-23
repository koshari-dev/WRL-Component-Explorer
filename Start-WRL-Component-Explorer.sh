#!/bin/bash
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
export LIBVA_DRIVER_NAME=i965
npm start
