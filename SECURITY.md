# Security policy

Security fixes target the latest public release, beginning with v1.0.85.
Earlier development versions are unsupported. This maintainer-led project
provides no guaranteed response time.

Check the repository Security tab for private vulnerability reporting. If it
is enabled, use it. Otherwise use an established private maintainer channel;
if none is available, request a private contact route in an issue without
publishing vulnerability details. This policy does not assert that private
reporting has been enabled.

Use synthetic reproductions and sanitized environment details. Do not post
credentials, encrypted production inputs, recipient topology, native auth
stores, service data or agent transcripts. Coordinate revocation or rotation
with the credential owner; deleting a file does not undo disclosure.

Review configuration before building or activating. Nix builds do not activate
Home Manager. Activation changes the home directory and requires explicit
operator authority. Native authentication and secret identities stay local.
