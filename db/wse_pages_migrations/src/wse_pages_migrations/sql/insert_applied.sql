-- Record a migration in the same transaction as its changes.
INSERT INTO public.version_info (version, description, checksum)
VALUES (%(version)s, %(description)s, %(checksum)s);
