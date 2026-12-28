# Security

## Report a vulnerability

Please do not open a public issue. Use GitHub's private reporting: open the [Security tab](https://github.com/elias-mw/blender-water-mcp/security) and choose **Report a vulnerability**.

Describe what an attacker could do, how to reproduce it, and which version you used. Fixes are made for the latest release only.

## What the server is meant to prevent

- An agent cannot run code through a tool.
- The server writes only to the folder given with `--output-dir`.
- Names that contain a path are refused.
- Existing files are replaced only when `overwrite` is true.
- Scripts stored in a given `.blend` file are not run.

A way around any of these is a vulnerability.

## What it does not prevent

- The server runs with your user rights. An agent can ask it to read any `.blend` file you can read.
- Blender itself opens the file. A manipulated `.blend` file could use a fault in Blender, so give the server only files you trust.
- Simulations and renders can use much processor time and disk space.
