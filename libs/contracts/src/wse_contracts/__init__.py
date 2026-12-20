"""Contracts shared between services (analogue of md-<domain>-shared).

Filled by the stages that introduce them: ``wiki_pages`` index schema (go 2, go 4), generated gRPC code for
``proto/embedding.proto`` (go 4, committed and checked in CI — decision D5). No runtime dependencies on purpose.
"""
