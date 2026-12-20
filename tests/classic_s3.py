# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jaxxen

"""Runs a command in which every `aws s3` uses the CLI's classic S3 client.

By default, one process at a time may use awscrt's, and upstream's blackbox tests describe the classic
one. This takes the lock that tells the CLI another process is using awscrt's already.
"""

import subprocess
import sys

from awscli.customizations.s3.factory import TransferManagerFactory
from awscrt.s3 import CrossProcessLock

lock = CrossProcessLock(TransferManagerFactory._CRT_PROCESS_LOCK_NAME)
lock.acquire()
sys.exit(subprocess.run(sys.argv[1:]).returncode)
