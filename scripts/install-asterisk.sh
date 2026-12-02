#!/bin/bash
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq asterisk asterisk-modules sox ffmpeg python3-pip python3-venv tftpd-hpa
asterisk -V
echo INSTALL_DONE
