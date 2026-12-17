class KathareelError(Exception):
    """Base error for the harness."""


class ConfigError(KathareelError):
    """Input or configuration is invalid."""


class ProviderError(KathareelError):
    """An external provider failed."""


class QCBlockedError(KathareelError):
    """Shots failed QC and the run cannot continue without review."""


class AssemblyError(KathareelError):
    """FFmpeg assembly failed."""
