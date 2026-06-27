# Data Safety

This public repository accepts only synthetic or explicitly authorized data.

Never commit production invoice exports, customer details, employee information,
owner overrides, generated operational reports, credentials, or private business
rules. The ignored `input/`, `runs/`, and `private-config/` paths are guardrails,
not substitutes for reviewing every commit.

If sensitive material is committed, stop publishing immediately. Removing the
working-tree file is insufficient because Git retains history; rotate any exposed
credentials and follow the repository host's documented history-removal process.

